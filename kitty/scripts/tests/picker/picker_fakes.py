"""What the Picker tests share besides the float host's fakes (float_fakes): the time, kitty's windows, tabs,
Sessions and Boss as the Window, Tab, Agent and Session pickers read them and the Session picker's load mode loads
them, and a float host kitty with the Picker's binary installed, as the launcher opens a Picker in it."""

from __future__ import annotations

import stat
import tempfile
import unittest
from collections.abc import Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Final, Generic, TypeVar

from float_fakes import ActionRunningBoss, FakeBordersModule, FakeTab, FakeWindow, Kitty
from kitty_float.host import KittyWindow, Later, LeaderChordTarget, leader_chord_target
from kitty_float.runner import combine_against
from pickers.launcher import ROW_FILE_PREFIX
from pickers.protocol import REPLY_VAR, VERSION
from pickers.session_load import KittySession, Loader
from pickers.sessions import Places, Restored
from pickers.windows import ListedTab

NOW: Final = 1_000_000_000.0
"""The time the tests' clocks stand at, in seconds since the epoch."""
HOME: Final = "/home/user"
"""The home directory the Window picker shows as `~`."""
DOCK_EDGE: Final = "left"
"""What a fake WindowList says of a dock: kitty returns its dock group."""
LEADER_CHORD_TITLE: Final = "Leader chord failed"
"""What the Leader chord's failures show under, as the launcher shows them."""


def run_reply(row: int) -> str:
    """The binary's reply that runs row `row`."""
    return f'{{"version":{VERSION},"run":{row}}}'


def delete_reply(row: int) -> str:
    """The binary's reply that deletes row `row`."""
    return f'{{"version":{VERSION},"delete":{row}}}'


@dataclass
class FakeChild:
    """kitty's Child: the program a window runs."""

    current_cwd: str | None = HOME


@dataclass
class FakeKittyWindow:
    """kitty's Window as the Window picker lists it."""

    id: int
    created_in_session_name: str = ""
    last_focused_at: float = 0.0
    """0 for a window never focused, as kitty starts it."""
    title: str = ""
    child: FakeChild = field(default_factory=FakeChild)


@dataclass
class FakeWindowList:
    """A tab's windows, docks included, as kitty's WindowList iterates them."""

    windows: list[FakeKittyWindow]
    docks: frozenset[int] = frozenset()
    os_window_docks: frozenset[int] = frozenset()
    """The docks among `docks` that dock to the OS window, not the tab."""

    def __iter__(self) -> Iterator[FakeKittyWindow]:
        return iter(self.windows)

    def dock_for_window_id(self, window_id: int) -> str | None:
        return DOCK_EDGE if window_id in self.docks else None

    def iter_tab_windows(self) -> Iterator[FakeKittyWindow]:
        return (window for window in self.windows if window.id not in self.os_window_docks)


@dataclass
class FakeKittyTab:
    windows: FakeWindowList
    title: str = ""
    name: str = ""
    active_window: FakeKittyWindow | None = None
    id: int = 0


@dataclass
class FakeTabManager:
    """One OS window's tabs."""

    tabs: list[FakeKittyTab]
    active_tab: FakeKittyTab | None = None
    os_window_id: int = 0
    wm_class: str = "kitty"

    def __iter__(self) -> Iterator[FakeKittyTab]:
        return iter(self.tabs)


class Unreadable:
    """kitty's OS windows, which the test must not read."""

    def __iter__(self) -> Iterator[FakeTabManager]:
        raise AssertionError("kitty's windows were read")


def kitty_tab(
    *windows: FakeKittyWindow,
    title: str = "",
    name: str = "",
    active: int | None = None,
    docks: tuple[FakeKittyWindow, ...] = (),
    tab_id: int = 0,
    os_window_docks: tuple[FakeKittyWindow, ...] = (),
) -> FakeKittyTab:
    """Tab `tab_id` of `windows`, the one with id `active` its active window, hosting the dock windows `docks` and
    the OS window's dock windows `os_window_docks` (listed after them, as kitty does)."""
    hosted = (*docks, *os_window_docks)
    window_list = FakeWindowList(
        [*windows, *hosted], frozenset(dock.id for dock in hosted), frozenset(dock.id for dock in os_window_docks)
    )
    active_window = next((window for window in windows if window.id == active), None)
    return FakeKittyTab(window_list, title, name, active_window, tab_id)


@dataclass
class BareBoss:
    """kitty's Boss with only what any Picker's launch relies on (PickerBoss: the float's part and Boss.combine): it
    neither lists, finds, focuses nor names windows, nor runs remote-control commands, so a source names each part it
    lacks. Unlike the float host's fakes (float_fakes.FakeBoss), which focus and name windows as kitty does."""

    window_id_map: dict[int, FakeWindow] = field(default_factory=dict[int, FakeWindow])

    def show_error(self, title: str, msg: str) -> None:
        raise AssertionError(f"kitty's error window showed {title}: {msg}")

    def mark_window_for_close(self, q: KittyWindow) -> None:
        raise AssertionError(f"window {q.id} was marked for close")

    def combine(self, action_definition: str, window_for_dispatch: KittyWindow | None = None) -> bool:
        raise AssertionError(f"`{action_definition}` ran")


def float_windows(*window_ids: int) -> dict[int, FakeWindow]:
    """kitty's window_id_map holding windows `window_ids`, as the float host's fakes."""
    tab = FakeTab(FakeBordersModule())
    return {window_id: FakeWindow(window_id, tab) for window_id in window_ids}


@dataclass
class WindowsBoss(ActionRunningBoss):
    """kitty's Boss as the Window picker uses it: its OS windows' tab managers, and focusing a window, which `log`
    records as ("focus", window id, whether its OS window is raised), and `activation_tokens` by the activation token
    it carried."""

    tab_managers: list[FakeTabManager] = field(default_factory=list[FakeTabManager])
    log: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])
    activation_tokens: list[str] = field(default_factory=list[str])

    @property
    def all_tab_managers(self) -> Iterator[FakeTabManager]:
        return iter(self.tab_managers)

    def set_active_window(
        self,
        window: KittyWindow,
        switch_os_window_if_needed: bool = False,
        for_keep_focus: bool = False,
        activation_token: str = "",
    ) -> None:
        self.log.append(("focus", window.id, switch_os_window_if_needed))
        self.activation_tokens.append(activation_token)


@dataclass
class RemoteWindowsBoss(WindowsBoss):
    """A WindowsBoss that also runs remote-control commands in its process, which `log` records as ("remote", *args)."""

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        self.log.append(("remote", *args))
        return None


SWITCH_TO_BETA: Final = ("remote", "action", "goto_session workspaces/beta.kitty-session")
"""The Workspaces port's switch to beta, as a RemoteWindowsBoss logs it."""


@dataclass
class TabsBoss(WindowsBoss):
    """A WindowsBoss that also finds a tab by id, as the Tab picker does: None once no OS window holds it."""

    def tab_for_id(self, tab_id: int) -> FakeKittyTab | None:
        return next((tab for manager in self.tab_managers for tab in manager if tab.id == tab_id), None)


@dataclass
class RemoteTabsBoss(TabsBoss, RemoteWindowsBoss):
    """A TabsBoss that also runs remote-control commands in its process, which `log` records as ("remote", *args)."""


@dataclass(frozen=True, slots=True)
class Background:
    """A program kitty runs in the background: its argv, its stdout and stderr fds, and what kitty calls once it ends
    (its wait status, or the error that kept it from starting)."""

    cmd: list[str]
    stdout: int | None
    stderr: int | None
    notify_on_death: Restored | None


@dataclass
class SessionsBoss(RemoteWindowsBoss):
    """A RemoteWindowsBoss that also runs programs in the background, as the Session picker runs ksession: each is
    kept in `background` for the test to end, and `log` records it as ("background", *argv); and closes OS windows,
    which `log` records as ("close-os-window", id)."""

    background: list[Background] = field(default_factory=list[Background])

    def run_background_process(
        self,
        cmd: list[str],
        *,
        notify_on_death: Restored | None = None,
        stdout: int | None = None,
        stderr: int | None = None,
    ) -> None:
        self.log.append(("background", *cmd))
        self.background.append(Background(cmd, stdout, stderr, notify_on_death))

    def mark_os_window_for_close(self, os_window_id: int) -> None:
        self.log.append(("close-os-window", os_window_id))


@dataclass
class FakeKittySession:
    """kitty's Session: one OS window a Session file defines, as tabs of one window each, by title."""

    tabs: list[object]
    active_tab_idx: int = 0
    focus_tab_spec: str | None = None

    @property
    def num_of_windows_in_definition(self) -> int:
        return len(self.tabs)


def parse_session(text: str) -> tuple[FakeKittySession, ...]:
    """kitty's parse of a Session file of `new_tab <title>`, `focus`, `focus_tab <spec>` and `new_os_window` lines,
    comments and blank lines skipped: one Session per OS window, an empty one before a leading `new_os_window` and for
    a file of no tab, as kitty yields them; `focus` makes the last tab the active one; any other line raises
    ValueError, as kitty does."""
    sessions: list[FakeKittySession] = []
    session = FakeKittySession([])
    for line in text.splitlines():
        command, _, value = line.partition(" ")
        if command == "new_os_window":
            sessions.append(session)
            session = FakeKittySession([])
        elif command == "new_tab":
            session.tabs.append(value)
        elif command == "focus":
            session.active_tab_idx = len(session.tabs) - 1
        elif command == "focus_tab":
            session.focus_tab_spec = value
        elif command and not command.startswith("#"):
            raise ValueError(f"Unknown command in session file: {command}")
    return (*sessions, session)


@dataclass
class FakeLoadingTabs(FakeTabManager):
    """One OS window's tabs, which loading adds a Session's to: a tab of one window per title, in the session it is
    given, ids counting on from `next_id`, the Session's active one made active; adding the tab titled `failing`
    raises. `log` records each load as ("load", titles, session name) while `no_fork` is set (starting_without_fork),
    else as ("load-forking", …), and each focus as ("focus-tab", tab id)."""

    log: list[tuple[object, ...]] = field(default_factory=list[tuple[object, ...]])
    next_id: int = 100
    failing: str | None = None
    no_fork: bool = False

    def add_tabs_from_session(self, session: KittySession, session_name: str = "") -> None:
        assert isinstance(session, FakeKittySession), "loading hands on what the parse returned"
        titles = tuple(str(title) for title in session.tabs)
        self.log.append(("load" if self.no_fork else "load-forking", titles, session_name))
        for index, title in enumerate(titles):
            if title == self.failing:
                raise OSError("fork failed")
            window = FakeKittyWindow(self.next_id, session_name, title=title)
            tab = kitty_tab(window, title=title, active=window.id, tab_id=self.next_id)
            self.tabs.append(tab)
            self.next_id += 1
            if index == session.active_tab_idx:
                self.active_tab = tab

    def set_active_tab(self, tab: ListedTab) -> bool:
        self.log.append(("focus-tab", tab.id))
        self.active_tab = next((kept for kept in self.tabs if kept.id == tab.id), None)
        return self.active_tab is not None


@contextmanager
def starting_without_fork(tabs: FakeLoadingTabs) -> Generator[None]:
    """How loading starts a tab's windows without forking kitty: `tabs` records its loads as such meanwhile."""
    tabs.no_fork = True
    try:
        yield
    finally:
        tabs.no_fork = False


@dataclass
class LoadingBoss(SessionsBoss):
    """A SessionsBoss that also finds an OS window's tabs, those of its FakeLoadingTabs managers, closes a tab without
    asking, which `log` records as ("close-tab", tab id), and matches tabs by `title:<title>`."""

    @property
    def os_window_map(self) -> dict[int, FakeLoadingTabs]:
        managers = (manager for manager in self.tab_managers if isinstance(manager, FakeLoadingTabs))
        return {manager.os_window_id: manager for manager in managers}

    def close_tab_no_confirm(self, tab: ListedTab) -> None:
        self.log.append(("close-tab", tab.id))
        for manager in self.tab_managers:
            manager.tabs = [kept for kept in manager.tabs if kept.id != tab.id]

    def match_tabs(self, match: str, all_tabs: Iterable[ListedTab] | None = None) -> Iterator[ListedTab]:
        assert all_tabs is not None, "loading matches among the tabs that stay"
        _, _, title = match.partition("title:")
        return (tab for tab in all_tabs if tab.title == title)


def fake_loader(kitty: LoadingBoss, tabs: FakeLoadingTabs, later: Later) -> Loader:
    """Load mode's Loader over `kitty`, parsing with parse_session, a tab per tick of `later`, each tab's windows
    started without forking kitty into `tabs`."""
    return Loader(kitty, parse_session, later, partial(starting_without_fork, tabs))


BossT = TypeVar("BossT", bound=ActionRunningBoss)


class FloatHost(Generic[BossT]):
    """A kitty whose float host is faked (float_fakes.Kitty), run by `boss`, with the Picker's binary installed in a
    temporary runtime dir."""

    def __init__(self, case: unittest.TestCase, kitty: Kitty, boss: BossT) -> None:
        self.kitty = kitty
        self.boss = boss
        kitty.boss = boss
        self.runtime_dir = Path(case.enterContext(tempfile.TemporaryDirectory()))
        self.binary = self.runtime_dir / "bin" / "kitty-picker"
        self.binary.parent.mkdir()
        self.binary.write_text("#!/bin/sh\n")
        self.binary.chmod(stat.S_IRWXU)

    def overlay(self) -> FakeWindow:
        """The newest overlay kitty has not removed: the last in the Target window's group but that window, since kitty
        launches each one on top and a hand back moves only the Target window (after a switch, the one it opened)."""
        return next(window for window in reversed(self.kitty.tab.group) if window is not self.kitty.pane)

    def row_files(self) -> list[Path]:
        return sorted(self.runtime_dir.glob(f"{ROW_FILE_PREFIX}*"))

    def reply(self, value: str) -> None:
        """The binary replies (a run runs at once against the Target window handed back), then exits: kitty removes
        the overlay, then runs what was left for later."""
        overlay = self.overlay()
        overlay.set_user_var(REPLY_VAR, value)
        self.kitty.close(overlay)
        self.kitty.tick()

    def press_leader(self, over: int) -> LeaderChordTarget:
        """`ctrl+space` pressed in window `over`, as the launcher takes the chord's Target window there
        (leader_chord_target): a Picker over it gives way and closes, kitty then removing it. Where the chord goes."""
        closing = len(self.boss.closing)
        target = leader_chord_target(self.boss, over, LEADER_CHORD_TITLE)
        for window in self.boss.closing[closing:]:
            assert isinstance(window, FakeWindow)
            self.kitty.close(window)
        self.kitty.tick()
        return target

    def run_chord(self, target: LeaderChordTarget, action: str) -> None:
        """A chord's leaf running `action` against the chord's Target window `target`, as the launcher runs one
        (combine_against, with the kind of the float that gave way to the chord), then kitty's later ticks."""
        window = self.boss.window_id_map[target.window_id]
        show = partial(self.boss.show_error, LEADER_CHORD_TITLE)
        _ = combine_against(self.boss, action, window, show, replaced=target.replaced)
        self.kitty.tick()


def places_under(home: Path, roots: tuple[Path, ...] = ()) -> Places:
    """The Session picker's places under `home`: its `sessions` dir, `ssh_config` and `ksession`, and the project
    folders' roots `roots`."""
    return Places(home, home / "sessions", home / "ssh_config", roots, home / "ksession")
