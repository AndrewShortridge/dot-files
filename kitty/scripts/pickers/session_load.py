"""The Session picker in load mode (`ctrl+space o`): the Session picker's rows (pickers.sessions), where Enter on a
ksession Session loads it into the Target window's OS window instead of restoring it as a new kitty.

Loading runs in kitty's process, on its main thread, once the Picker has
closed, with no remote-control round trip, one Session tab per main-loop tick:
- on the run's tick, kitty parses the Session file (`kitty.session.parse_session`,
  the parser of `kitty --session`), so a file kitty cannot read or parse fails
  the run before anything changes; the first OS window the file defines with a
  window in it is the one loaded, and its first tab is added;
- on each later tick, its next tab is added after the others;
- on the last, the tab the file focuses (`focus_tab`, else its active tab) is
  focused, and only then are the OS window's other tabs closed without asking,
  except the tab the Picker was opened from, so kitty never quits for want of a
  tab.

Each tab goes through kitty's own `TabManager.add_tabs_from_session`, the path
`kitty --session` takes, handed a copy of the Session holding that tab alone,
so its layout, split sizes, working directories, programs and focused window
come out as kitty lays them out. Its windows' programs start without forking
kitty (kitty_float.spawn `NoFork.starting_session_windows`), which keeps a
tick inside an open's 16 ms, where adding the whole Session with kitty's fork
holds kitty's main thread several times as long (docs/adr/0004 holds the
measurements and the checks against kitty's whole-Session add). The limit
accepted: a tab of four or more windows takes one tick over 16 ms; the user's
Sessions have at most two windows a tab. Without a system python3
(kitty_float.spawn.session_python) the windows fork kitty, as
`kitty --session` does.

The added tabs join the Workspace of the Picker's tab (windows.tab_workspace),
the one shown, so the tab bar's `session:~ or session:^$` filter shows them.
A failure on the run's tick raises RunFailed with the OS window's tabs as they
were, and the run is not recorded; one on a later tick closes the tabs added so
far and shows in kitty's error window, though the run is recorded, as a run
counts once it starts. Every other row runs as under `s`.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Final, Protocol, cast, runtime_checkable

from kitty_float.host import AddTimer, KittyInternalsMissing, KittyWindow, Later, later_by
from kitty_float.spawn import load_no_fork, session_python

from pickers.sessions import SESSIONS_KITTY, SessionPicker, SessionsKitty, picker
from pickers.source import (
    RELIED_ON_BY,
    Opening,
    RunFailed,
    failure_title,
    kitty_function,
    kitty_options,
    missing_internals,
)
from pickers.windows import ListedTab, TabManager, tab_workspace

TITLE: Final = "Load session"
PLACEHOLDER: Final = "Load a session into this OS window…"
PARSE_SESSION: Final = "kitty.session.parse_session"


@runtime_checkable
class KittySession(Protocol):
    """Mirrors the part of kitty.session.Session loading reads and sets: one OS window a Session file defines."""

    tabs: list[object]
    """Its tabs, in order (kitty.session.Tab, handed back to kitty)."""
    active_tab_idx: int
    """The tab kitty focuses once they are added, unless `focus_tab_spec` names one."""
    focus_tab_spec: str | None
    """The file's `focus_tab`: a tab's index among them, or a tab match expression; None for none."""

    @property
    def num_of_windows_in_definition(self) -> int:
        """How many windows the file defines in this OS window; 0 for the default tab kitty adds to an empty one."""
        ...


ParseSession = Callable[[str], Sequence[KittySession]]
"""kitty's parse of a Session file's text: one KittySession per OS window it defines; raises ValueError naming what
kitty cannot parse."""
StartingWindows = Callable[[], AbstractContextManager[None]]
"""Entered around adding one tab: how its windows' programs start."""


class LoadingTabs(TabManager, Protocol):
    """Mirrors the part of kitty.tabs.TabManager loading uses besides listing: adding and focusing tabs."""

    def add_tabs_from_session(self, session: KittySession, session_name: str = "") -> None:
        """Add the Session's tabs after the others, in the session `session_name` ('' for the OS window's), and
        focus the one the Session focuses."""
        ...

    def set_active_tab(self, tab: ListedTab) -> bool: ...


@runtime_checkable
class Loading(Protocol):
    """kitty's Boss finds an OS window's tabs, closes a tab without asking, matches tabs as `focus_tab` does and
    shows an error."""

    @property
    def os_window_map(self) -> Mapping[int, LoadingTabs]: ...
    def close_tab_no_confirm(self, tab: ListedTab) -> None: ...
    def match_tabs(self, match: str, all_tabs: Iterable[ListedTab] | None = None) -> Iterator[ListedTab]: ...
    def show_error(self, title: str, msg: str) -> None: ...


LOADING: Final = (Loading, "Boss.os_window_map/close_tab_no_confirm/match_tabs/show_error")


@dataclass(frozen=True, slots=True)
class Loader:
    """Loads Session files through kitty's Boss `kitty` and Session parser `parse`, a tab per tick of kitty's main
    loop (`later`), each tab's windows started as `starting` says."""

    kitty: Loading
    parse: ParseSession
    later: Later
    starting: StartingWindows

    def load(self, target: KittyWindow, path: Path, shown: str) -> None:
        """Load the Session file `path` (`shown` in errors) into the Target window's OS window: add its first tab now
        and the rest on later ticks, then close every other tab but the Target window's. Raises RunFailed, with the OS
        window's tabs as they were, when the file cannot be read or parsed or defines no window, when kitty fails to
        add the first tab, or when the OS window has gone."""
        session = _first_with_windows(path, shown, self.parse)
        tabs = self.kitty.os_window_map.get(target.os_window_id)
        if tabs is None:
            raise RunFailed(f"OS window {target.os_window_id} is gone")
        before = tuple(tabs)
        picker_tab = next((tab for tab in before if tab.id == target.tab_id), None)
        workspace = None if picker_tab is None else tab_workspace(picker_tab)
        staged = _Staged(
            self, session, shown, target.os_window_id, target.tab_id, frozenset(tab.id for tab in before), workspace
        )
        # kitty raises whatever launching a window raises (a missing program, posix_spawn failing): the tabs added so
        # far go, so the OS window keeps the tabs it had, and the cause shows in kitty's error window.
        try:
            staged.add(tabs)
        except Exception as error:
            staged.close(tabs, staged.added)
            raise RunFailed(_cannot_load(shown, error)) from error
        staged.go_on(tabs)


@dataclass(slots=True)
class _Staged:
    """One load under way: the Session `session` (`shown` in errors) going into OS window `os_window_id`, beside the
    Picker's tab `picker_tab` and the tabs `before` it had, in the Workspace `workspace` (None for the OS window's)."""

    loader: Loader
    session: KittySession
    shown: str
    os_window_id: int
    picker_tab: int
    before: frozenset[int]
    workspace: str | None
    next_tab: int = 0
    """The Session's tab added next."""
    added: list[int] = field(default_factory=list[int])
    """The tabs kitty has added, in order: one per Session tab."""

    def add(self, tabs: LoadingTabs) -> None:
        """Add the Session's next tab to `tabs`, the OS window's; raises what kitty raises."""
        known = self.before.union(self.added)
        one = _one_tab(self.session, self.next_tab)
        self.next_tab += 1
        try:
            with self.loader.starting():
                tabs.add_tabs_from_session(one, self.workspace or "")
        finally:
            self.added.extend(tab.id for tab in tabs if tab.id not in known)

    def close(self, tabs: LoadingTabs, ids: Collection[int]) -> None:
        """Close the tabs of `tabs` whose ids are among `ids`."""
        for tab in tuple(tabs):
            if tab.id in ids:
                self.loader.kitty.close_tab_no_confirm(tab)

    def go_on(self, tabs: LoadingTabs) -> None:
        """Add the next tab on a later tick, or, with every tab added, focus and close (`_finish`)."""
        if self.next_tab < len(self.session.tabs):
            self.loader.later(self._next)
        else:
            self._finish(tabs)

    def _next(self) -> None:
        """On a later tick, add the next tab; a failure, or the OS window having closed, shows in kitty's error
        window. Never raises a failure of the load: kitty would only log it."""
        kitty = self.loader.kitty
        tabs = kitty.os_window_map.get(self.os_window_id)
        if tabs is None:
            message = f"OS window {self.os_window_id} closed while {self.shown} was loading"
            kitty.show_error(failure_title(TITLE), message)
            return
        try:
            self.add(tabs)
        except Exception as error:
            self.close(tabs, self.added)
            kitty.show_error(failure_title(TITLE), _cannot_load(self.shown, error))
            return
        self.go_on(tabs)

    def _finish(self, tabs: LoadingTabs) -> None:
        """Focus the tab the Session focuses, then close the tabs the OS window had, but the Picker's."""
        focused = self._focused(tuple(tabs))
        if focused is not None:
            tabs.set_active_tab(focused)
        self.close(tabs, self.before - {self.picker_tab})

    def _focused(self, shown: Sequence[ListedTab]) -> ListedTab | None:
        """The tab of `shown` kitty focuses after adding the whole Session (TabManager.add_tabs_from_session): the
        added tab `focus_tab` names by index (clamped), else the first of the tabs that stay it matches, else the
        Session's active tab, else the Picker's; None when that tab has closed meanwhile."""
        index = self.session.active_tab_idx
        spec = self.session.focus_tab_spec
        if spec is not None:
            try:
                index = max(0, min(int(spec.strip()), len(self.added) - 1))
            except ValueError:
                staying = [tab for tab in shown if tab.id == self.picker_tab or tab.id in self.added]
                matched = next(self.loader.kitty.match_tabs(spec.strip(), staying), None)
                if matched is not None:
                    return matched
        tab_id = self.added[index] if 0 <= index < len(self.added) else self.picker_tab
        return next((tab for tab in shown if tab.id == tab_id), None)


def _one_tab(session: KittySession, index: int) -> KittySession:
    """`session` holding only its tab `index`, focused: what one tick adds."""
    one = copy.copy(session)
    one.tabs = [session.tabs[index]]
    one.active_tab_idx = 0
    one.focus_tab_spec = None
    return one


def _first_with_windows(path: Path, shown: str, parse: ParseSession) -> KittySession:
    """The first OS window the Session file `path` (`shown` in errors) defines a window in; raises RunFailed when it
    cannot be read or parsed or defines none."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise RunFailed(f"cannot read {shown}: {error}") from error
    try:
        sessions = parse(text)
    except ValueError as error:
        raise RunFailed(_cannot_load(shown, error)) from error
    session = next((session for session in sessions if session.num_of_windows_in_definition > 0), None)
    if session is None:
        raise RunFailed(f"{shown} opens no window")
    return session


def _cannot_load(shown: str, error: BaseException) -> str:
    """What a failed load of the Session file `shown` says."""
    return f"cannot load {shown}: {error}"


def kitty_parse_session() -> ParseSession:
    """kitty's Session file parser over its live options; raises KittyInternalsMissing when kitty lacks it."""
    parse = kitty_function("kitty.session", "parse_session")
    return partial(_parsed, parse, kitty_options())


def _parsed(parse: Callable[..., object], options: object, text: str) -> tuple[KittySession, ...]:
    """The OS windows `parse` (kitty's parse_session) reads off `text` under kitty's `options`; raises ValueError as
    it does, and KittyInternalsMissing when its result has another shape (a kitty upgrade changed it)."""
    parsed = parse(text, options)
    if not isinstance(parsed, Iterator):
        raise KittyInternalsMissing(f"{PARSE_SESSION}() -> Iterator[Session]", RELIED_ON_BY)
    items = tuple(cast("Iterable[object]", parsed))  # basedpyright narrows to Iterator[Unknown]
    sessions = tuple(item for item in items if isinstance(item, KittySession))
    if len(sessions) != len(items):
        missing = "num_of_windows_in_definition/tabs/active_tab_idx/focus_tab_spec"
        raise KittyInternalsMissing(f"{PARSE_SESSION}() Session.{missing}", RELIED_ON_BY)
    return sessions


def starting_windows() -> StartingWindows:
    """How a loaded tab's windows start: through the system Python without forking kitty, or, with none, as kitty
    starts them. Raises KittyInternalsMissing when kitty lacks what the no-fork start swaps."""
    python = session_python()
    if python is None:
        return nullcontext
    return partial(load_no_fork().starting_session_windows, python)


def source(opening: Opening) -> SessionPicker:
    """The Session picker in load mode over the running kitty, ranked by the opening's ranks.

    Raises KittyInternalsMissing when kitty's Boss lacks what the Session picker uses or cannot find an OS window's
    tabs, close or match a tab or show an error, or when kitty has no Session file parser, timers or no-fork start.
    """
    boss = opening.boss
    if not (isinstance(boss, SessionsKitty) and isinstance(boss, Loading)):
        raise missing_internals(boss, (*SESSIONS_KITTY, LOADING))
    later = later_by(cast("AddTimer", kitty_function("kitty.fast_data_types", "add_timer")))
    loader = Loader(boss, kitty_parse_session(), later, starting_windows())
    return picker(boss, opening, loader.load)
