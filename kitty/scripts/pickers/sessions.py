"""The Session picker's Picker source: this kitty's OS windows, the ksession Sessions not open in it, the ssh hosts of
~/.ssh/config and the project folders with neither.

Rows come in four kinds, named by the category cell on their right:
- Window: an OS window of this kitty, titled by its project name when its
  class is `kitty-project-<name>`, else by its active window's title (its
  most recently focused other window while that is the Sidebar). Most
  recently focused first, the Target window's OS window last. Enter focuses
  it, raising it; one closed while the Picker was open fails the run with
  `OS window <id> is gone`.
- Session: a ksession Session (`<sessions dir>/<name>.conf`) not open here,
  where open means an OS window of this kitty has the class
  `kitty-project-<name>`. Enter runs `ksession restore <name>` in the
  background (it starts a new kitty process, so the Session stays listed in
  this one). A missing ksession binary fails the run; a restore that fails
  later shows its output in kitty's error window, though its run is recorded.
  In load mode (`ctrl+space o`, pickers.session_load) Enter loads it into the
  Target window's OS window instead.
- SSH: a concrete Host alias of ~/.ssh/config (pickers.ssh_hosts) whose
  `kitty-project-ssh-<host>` OS window is not open. Enter opens a new OS window
  of that class in this kitty running `ssh <host>`.
- Folder: an immediate subdirectory of a KSESSION_PROJECT_ROOTS root with
  neither a Session nor an open OS window under its key (`folders`). Enter
  opens a new OS window of class `kitty-project-<key>` in this kitty, in it,
  so `ksession save <key>` saves it under that name.

A run is recorded under the row's key: the project name of a Window (none for
a window of no project), the Session's name, `ssh-<host>`, the folder's key; a
project's Window, Session and folder rows share it. With an empty query the
rows run before come first, most frecent first; the rest keep the kind order
above. Where to read and what to run come from kitty's environment (`Places`).

`ctrl+d` deletes a row (`SessionPicker.delete`), as session-picker.sh's `d`
did: a Window's OS window closes; a Session is deleted by `ksession rm <name>`
in the background, which fails as a restore does; an ssh host or a folder
keeps everything on disk, its use is forgotten and the Picker hides it for
this open. The launcher forgets every deleted row's use.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import IO, ClassVar, Final, Literal, Protocol, runtime_checkable

from kitty_float.host import KittyWindow

from pickers.files import visible_stems
from pickers.frecency import frecent_first
from pickers.protocol import Field, Row
from pickers.row_text import counted, home_relative
from pickers.source import DeleteFailed, Opening, PickerBoss, RunFailed, failure_title, missing_internals
from pickers.ssh_hosts import ssh_hosts
from pickers.tabs import live_window_going_to, window_to_focus
from pickers.windows import (
    FOCUSING,
    LISTING,
    NO_CWD,
    UNTITLED,
    Focusing,
    ListedWindow,
    Listing,
    TabManager,
    focus_order,
    own_windows,
)
from pickers.workspaces import REMOTE_CONTROL, RemoteControlled

TITLE: Final = "Session picker"
PLACEHOLDER: Final = "Go to or open a session…"
PROJECT_CLASS: Final = "kitty-project-"
"""Before a project's name, the class of its OS window: ksession restores a Session under it."""
SSH_KEY: Final = "ssh-"
"""Before an ssh host, its usage key and its OS window's project name."""
SESSIONS_DIR_ENV: Final = "KITTY_PROJECT_SESSIONS_DIR"
"""Where ksession keeps its Sessions, as ksession reads it; default ~/.config/kitty/sessions."""
SESSION_SUFFIX: Final = ".conf"
ROOTS_ENV: Final = "KSESSION_PROJECT_ROOTS"
"""The project folders' roots, colon-separated; unset for DEFAULT_ROOTS, empty for none."""
DEFAULT_ROOTS: Final = ("Desktop/Personal-Projects", "Desktop")
"""The project folders' roots while ROOTS_ENV is unset, under the home directory."""
KSESSION_ENV: Final = "KSESSION_IMPL"
"""The ksession binary; default ~/.local/bin/ksession."""
INSTALL_KSESSION: Final = "`make install` in ~/.config/kitty/scripts/ksession-rs"
"""How a missing ksession binary's error says to install it."""
_DESCRIPTION: Final = re.compile(r"#\s*description:\s*", re.IGNORECASE)
"""A Session file's description line, before the description."""
_MAX_OUTPUT: Final = 4096
"""How much of a failed ksession's output its error shows, in bytes."""


KsessionVerb = Literal["restore", "rm"]
"""What the Session picker runs ksession to do to a Session: restore it, or delete it."""


Restored = Callable[[int, Exception | None], None]
"""Called on kitty's main thread once a background process ends: its wait status, or the error that kept it from
starting (and -1)."""
Load = Callable[[KittyWindow, Path, str], None]
"""Loads the Session file at this path, shown in errors as the text given, into the Target window's OS window (load
mode); raises RunFailed when it cannot."""


@runtime_checkable
class Restoring(Protocol):
    """kitty's Boss runs a program in the background and calls back when it ends."""

    def run_background_process(
        self,
        cmd: list[str],
        *,
        notify_on_death: Restored | None = None,
        stdout: int | None = None,
        stderr: int | None = None,
    ) -> None: ...


RESTORING: Final = (Restoring, "Boss.run_background_process")


@runtime_checkable
class OSWindowClosing(Protocol):
    """kitty's Boss closes an OS window by its id, without asking, as its own close_os_window does once confirmed."""

    def mark_os_window_for_close(self, os_window_id: int) -> None: ...


OS_WINDOW_CLOSING: Final = (OSWindowClosing, "Boss.mark_os_window_for_close")


@runtime_checkable
class SessionsKitty(Listing, Focusing, Restoring, RemoteControlled, OSWindowClosing, Protocol):
    """The part of kitty's Boss the Session picker lists, runs and deletes rows through."""


SESSIONS_KITTY: Final = (LISTING, FOCUSING, RESTORING, REMOTE_CONTROL, OS_WINDOW_CLOSING)
"""The parts of SessionsKitty, as missing_internals names them."""


@dataclass(frozen=True, slots=True)
class Places:
    """Where the Session picker reads its rows from and what it runs."""

    home: Path
    sessions_dir: Path
    ssh_config: Path
    roots: tuple[Path, ...]
    """The project folders' roots, in order."""
    ksession: Path
    """The ksession binary."""

    @classmethod
    def of(cls, environ: Mapping[str, str], home: Path) -> Places:
        """The places kitty's environment `environ` and the home directory `home` name."""
        sessions_dir = environ.get(SESSIONS_DIR_ENV) or str(home / ".config" / "kitty" / "sessions")
        ksession = environ.get(KSESSION_ENV) or str(home / ".local" / "bin" / "ksession")
        ssh_config = home / ".ssh" / "config"
        return cls(home, Path(sessions_dir), ssh_config, project_roots(environ, home), Path(ksession))


def project_roots(environ: Mapping[str, str], home: Path) -> tuple[Path, ...]:
    """The project folders' roots ROOTS_ENV names (DEFAULT_ROOTS under `home` while unset), empty entries left out."""
    roots = environ.get(ROOTS_ENV)
    if roots is None:
        return tuple(home / root for root in DEFAULT_ROOTS)
    return tuple(Path(root) for root in roots.split(":") if root)


def project_name(wm_class: str) -> str | None:
    """The project an OS window of class `wm_class` holds: `<name>` of `kitty-project-<name>`; None for any other."""
    name = wm_class.removeprefix(PROJECT_CLASS)
    return name if name and name != wm_class else None


@dataclass(frozen=True, slots=True)
class OSWindowEntry:
    """An OS window of this kitty."""

    KIND: ClassVar[str] = "Window"
    os_window_id: int
    title: str
    project: str | None
    """The project its class names; None when it is no project's."""
    tab_count: int
    cwd: str | None
    """Its shown window's working directory; None when kitty cannot read it."""
    last_focused_at: float
    """When its most recently focused window but the docks got focus; 0 when none ever did."""
    holds_target: bool

    @property
    def key(self) -> str | None:
        return self.project

    def footer(self, home: str) -> tuple[Field, ...]:
        return Field(f"OS window {self.os_window_id}"), Field(counted(self.tab_count, "tab")), Field(self.cwd or NO_CWD)


@dataclass(frozen=True, slots=True)
class SessionEntry:
    """A ksession Session not open in this kitty."""

    KIND: ClassVar[str] = "Session"
    name: str
    path: Path
    description: str | None

    @property
    def title(self) -> str:
        return self.name

    @property
    def key(self) -> str:
        return self.name

    def footer(self, home: str) -> tuple[Field, ...]:
        shown = Field(home_relative(str(self.path), home))
        return (shown,) if self.description is None else (Field(self.description), shown)


@dataclass(frozen=True, slots=True)
class HostEntry:
    """An ssh host whose OS window is not open in this kitty."""

    KIND: ClassVar[str] = "SSH"
    host: str

    @property
    def title(self) -> str:
        return self.host

    @property
    def key(self) -> str:
        return SSH_KEY + self.host

    def footer(self, home: str) -> tuple[Field, ...]:
        return (Field(f"ssh {self.host}"),)


@dataclass(frozen=True, slots=True)
class FolderEntry:
    """A project folder with neither a Session nor an OS window open under its key."""

    KIND: ClassVar[str] = "Folder"
    key: str
    path: Path

    @property
    def title(self) -> str:
        return self.key

    def footer(self, home: str) -> tuple[Field, ...]:
        return (Field(home_relative(str(self.path), home)),)


Entry = OSWindowEntry | SessionEntry | HostEntry | FolderEntry


def os_windows(tab_managers: Iterable[TabManager], target_window_id: int) -> tuple[OSWindowEntry, ...]:
    """The OS windows of `tab_managers`, most recently focused first (ties in kitty's order), the Target window's
    last."""
    return focus_order(
        (_os_window(manager, target_window_id) for manager in tab_managers), lambda entry: entry.holds_target
    )


def _os_window(manager: TabManager, target_window_id: int) -> OSWindowEntry:
    tabs = tuple(manager)
    shown = _shown(manager)
    project = project_name(manager.wm_class)
    title = project or (shown.title if shown is not None else "") or UNTITLED
    return OSWindowEntry(
        manager.os_window_id,
        title,
        project,
        len(tabs),
        None if shown is None else shown.child.current_cwd,
        max((window.last_focused_at for tab in tabs for window in own_windows(tab)), default=0.0),
        any(window.id == target_window_id for tab in tabs for window in tab.windows),
    )


def _shown(manager: TabManager) -> ListedWindow | None:
    """The window going to the OS window `manager` holds the tabs of focuses: its active tab's (window_to_focus)."""
    active_tab = manager.active_tab
    return None if active_tab is None else window_to_focus(active_tab)


def description(session: Path) -> str | None:
    """The description in the Session file `session`'s leading comments (`# Description: …`, as ksession writes
    it first); None when it has none or cannot be read."""
    try:
        with session.open(encoding="utf-8", errors="replace") as lines:
            for line in lines:
                if not line.startswith("#"):
                    return None
                if (found := _DESCRIPTION.match(line)) is not None:
                    return line[found.end() :].strip() or None
    except OSError:  # it went or became unreadable since the listing: a footer without its description
        return None
    return None


def folders(roots: Sequence[Path], taken: Callable[[str], bool]) -> list[FolderEntry]:
    """The project folders: each root's immediate subdirectories (symlinks followed, hidden ones left out) in root
    order, then by name. A folder's key is its name; one whose name an earlier folder has keys `<root name>-<name>`,
    and is left out when that is taken too. A folder whose key is `taken` (by a Session or an open OS window) is left
    out. A missing root has none; raises OSError when one cannot be read otherwise."""
    listed: dict[str, Path] = {}
    for root in roots:
        for path in _subdirectories(root):
            key = path.name if path.name not in listed else f"{root.name}-{path.name}"
            if key not in listed and not taken(key):
                listed[key] = path
    return [FolderEntry(key, path) for key, path in listed.items()]


def _subdirectories(root: Path) -> Iterator[Path]:
    try:
        entries = sorted(os.scandir(root), key=lambda entry: entry.name)
    except (FileNotFoundError, NotADirectoryError):
        return
    yield from (root / entry.name for entry in entries if not entry.name.startswith(".") and entry.is_dir())


class SessionPicker:
    """The Session picker's rows and how they run: this kitty's OS windows (from `kitty`), the ksession Sessions,
    ssh hosts and project folders `places` names, those of rank above 0 in `ranks` (by usage key) moved to the front,
    highest first; focusing, restoring and launching go through `kitty`. With `load` (load mode,
    pickers.session_load), a Session row loads its file into the Target window's OS window instead of restoring it."""

    def __init__(
        self,
        kitty: SessionsKitty,
        target_window_id: int,
        places: Places,
        ranks: Mapping[str, int],
        load: Load | None = None,
    ) -> None:
        self._kitty = kitty
        self._places = places
        self._ranks = ranks
        self._load = load
        windows = os_windows(kitty.all_tab_managers, target_window_id)
        open_projects = {entry.project for entry in windows if entry.project is not None}
        names = visible_stems(places.sessions_dir, SESSION_SUFFIX)
        saved = set(names)
        entries: list[Entry] = [
            *windows,
            *(_session(places.sessions_dir, name) for name in names if name not in open_projects),
            *(
                HostEntry(host)
                for host in ssh_hosts(places.ssh_config, places.home)
                if SSH_KEY + host not in open_projects
            ),
            *folders(places.roots, lambda key: key in saved or key in open_projects),
        ]
        self._entries = tuple(frecent_first(entries, self._rank, len(entries)))

    def rows(self) -> tuple[Row, ...]:
        home = str(self._places.home)
        return tuple(
            Row(
                entry.title,
                cells=(Field(entry.KIND, search=True),),
                footer=entry.footer(home),
                frecency=self._rank(entry),
            )
            for entry in self._entries
        )

    def run(self, boss: PickerBoss, target: KittyWindow, row: int) -> None:
        """Focus the row's OS window, restore (or in load mode load) its Session, or open an OS window for its ssh
        host or folder; raises RunFailed when the OS window or the folder has gone, the ksession binary is missing,
        or the load fails."""
        match self._entries[row]:
            case OSWindowEntry(os_window_id=os_window_id):
                self._focus(os_window_id)
            case SessionEntry(name=name, path=path):
                if self._load is None:
                    self._restore(boss, name)
                else:
                    self._load(target, path, home_relative(str(path), str(self._places.home)))
            case HostEntry(host=host) as entry:
                self._launch(entry.key, f"--title={entry.key}", "ssh", host)
            case FolderEntry(key=key, path=path):
                if not path.is_dir():
                    raise RunFailed(f"folder {path} is gone")
                self._launch(key, f"--cwd={path.absolute()}")

    def usage_key(self, row: int) -> str | None:
        """A run is recorded under the row's key; a Window of no project's is not recorded."""
        return self._entries[row].key

    def delete(self, boss: PickerBoss, row: int) -> None:
        """Close the row's OS window (nothing when it has gone), delete its Session with `ksession rm`, or nothing for
        an ssh host or a folder; raises DeleteFailed when the ksession binary is missing."""
        match self._entries[row]:
            case OSWindowEntry(os_window_id=os_window_id):
                self._close_os_window(os_window_id)
            case SessionEntry(name=name):
                if (missing := _missing_ksession(self._places.ksession)) is not None:
                    raise DeleteFailed(missing)
                self._ksession(boss, "rm", name)
            case HostEntry() | FolderEntry():
                pass

    def _rank(self, entry: Entry) -> int:
        key = entry.key
        return 0 if key is None else self._ranks.get(key, 0)

    def _focus(self, os_window_id: int) -> None:
        """Focus OS window `os_window_id`'s shown window, raising it; raises RunFailed when it has gone."""
        manager = next((tabs for tabs in self._kitty.all_tab_managers if tabs.os_window_id == os_window_id), None)
        window = live_window_going_to(self._kitty, None if manager is None else manager.active_tab)
        if window is None:
            raise RunFailed(f"OS window {os_window_id} is gone")
        self._kitty.set_active_window(window, switch_os_window_if_needed=True)

    def _restore(self, errors: PickerBoss, name: str) -> None:
        """Start `ksession restore <name>`; raises RunFailed when the ksession binary is missing."""
        if (missing := _missing_ksession(self._places.ksession)) is not None:
            raise RunFailed(missing)
        self._ksession(errors, "restore", name)

    def _close_os_window(self, os_window_id: int) -> None:
        """Close OS window `os_window_id` without asking; nothing when it has gone."""
        if any(tabs.os_window_id == os_window_id for tabs in self._kitty.all_tab_managers):
            self._kitty.mark_os_window_for_close(os_window_id)

    def _ksession(self, errors: PickerBoss, verb: KsessionVerb, name: str) -> None:
        """Start `ksession <verb> <name>`, its output to an anonymous file that a failure's error shows.

        Through kitty's run_background_process, which forks kitty (about 18 ms for a 170 MB kitty, docs/adr/0003)
        and never waits for ksession: it calls back once the process ends.
        """
        with ExitStack() as stack:
            output = stack.enter_context(tempfile.TemporaryFile())
            self._kitty.run_background_process(
                [str(self._places.ksession), verb, name],
                notify_on_death=partial(_ksession_ended, errors, verb, name, output),
                stdout=output.fileno(),
                stderr=output.fileno(),
            )
            stack.pop_all()  # the callback closes it

    def _launch(self, project: str, *args: str) -> None:
        """Open a new OS window of this kitty in project `project`'s class, `args` the rest of its `launch`."""
        self._kitty.call_remote_control(
            None, ("launch", "--type=os-window", f"--os-window-class={PROJECT_CLASS}{project}", *args)
        )


def _session(sessions_dir: Path, name: str) -> SessionEntry:
    path = sessions_dir / f"{name}{SESSION_SUFFIX}"
    return SessionEntry(name, path, description(path))


def _missing_ksession(ksession: Path) -> str | None:
    """Why the ksession binary `ksession` cannot run, and how to install it; None when it can."""
    if os.access(ksession, os.X_OK):
        return None
    return f"the ksession binary {ksession} is missing or not executable; install it with {INSTALL_KSESSION}"


def _ksession_ended(
    errors: PickerBoss, verb: KsessionVerb, name: str, output: IO[bytes], status: int, error: Exception | None
) -> None:
    """kitty calls this once `ksession <verb> <name>` has ended (or failed to start, with `error`): a failure shows
    in kitty's error window with its output. Never raises: kitty would only log it."""
    with output:
        message = _ksession_failure(verb, name, output, status, error)
    if message is not None:
        errors.show_error(failure_title(TITLE), message)


def _ksession_failure(
    verb: KsessionVerb, name: str, output: IO[bytes], status: int, error: Exception | None
) -> str | None:
    """What went wrong with `ksession <verb> <name>`, ended with wait status `status`; None when nothing did."""
    if error is not None:
        return f"ksession {verb} {name} could not start: {error}"
    code = os.waitstatus_to_exitcode(status)
    if code == 0:
        return None
    try:
        output.seek(0)
        said = output.read(_MAX_OUTPUT).decode(errors="replace").strip()
    except OSError as read_error:
        said = f"(its output cannot be read: {read_error})"
    return f"ksession {verb} {name} failed (exit {code}):\n{said}"


def source(opening: Opening) -> SessionPicker:
    """The Session picker over the running kitty's OS windows and the places its environment names, ranked by the
    opening's ranks.

    Raises KittyInternalsMissing when kitty's Boss cannot list its tab managers, find or focus a window, run a
    background process, run remote-control commands or close an OS window.
    """
    boss = opening.boss
    if not isinstance(boss, SessionsKitty):
        raise missing_internals(boss, SESSIONS_KITTY)
    return picker(boss, opening)


def picker(kitty: SessionsKitty, opening: Opening, load: Load | None = None) -> SessionPicker:
    """The Session picker over kitty's Boss `kitty` and the places kitty's environment names, ranked by the opening's
    ranks; with `load`, in load mode."""
    return SessionPicker(kitty, opening.target_window_id, Places.of(os.environ, Path.home()), opening.ranks, load)
