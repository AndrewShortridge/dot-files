"""Test doubles for Workspace snapshots: kitty's tab and window objects, a Boss over them, and a main loop with a clock.

The fake Boss answers an in-process `ls` from the same objects, as kitty
does, so the kitty object reader and its `ls` fallback can be compared on one
kitty. Lives in the package next to fakes.py for the same reason. `no_repos`
gives the row step Workspace repos that find no repository, so a row step
run from inside this repo's checkout shows no Repo status. FakeRepoFiles and
FakeSpawner stand in for the Repo status store's files and dirty checks.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from kitty_workspaces_reports import WindowReportStore

from kitty_workspaces.fakes import FakeClock
from kitty_workspaces.kitty_objects import SESSION_SKIP_VAR
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR
from kitty_workspaces.repo_files import PathKind
from kitty_workspaces.repo_status import Dirty
from kitty_workspaces.workspace_repos import WorkspaceRepos


@dataclass
class FakeRepoFiles:
    """git directories holding nothing but a `HEAD`, read from `heads` (git directory to its bytes) when asked."""

    heads: dict[str, bytes] = field(default_factory=dict[str, bytes])

    def kind(self, path: str) -> PathKind:
        raise FileNotFoundError(path)

    def read_bytes(self, path: str, limit: int) -> bytes:
        head = self.heads.get(os.path.dirname(path)) if os.path.basename(path) == "HEAD" else None
        if head is None:
            raise FileNotFoundError(path)
        return head[:limit]

    def real_path(self, path: str) -> str:
        return path


@dataclass(eq=False)
class FakeCheck:
    """A dirty check that runs until the test `finish`es it."""

    work_tree: str
    outcome: Dirty | None = None
    closed: bool = False

    def poll(self) -> Dirty | None:
        return self.outcome

    def close(self) -> None:
        self.closed = True

    def finish(self, dirty: Dirty) -> None:
        self.outcome = dirty


@dataclass
class FakeSpawner:
    """Starts FakeChecks, every one it started kept in `started`; with `fails`, each start fails as without git."""

    started: list[FakeCheck] = field(default_factory=list[FakeCheck])
    fails: bool = False

    def start(self, work_tree: str) -> FakeCheck:
        if self.fails:
            raise FileNotFoundError(work_tree)
        check = FakeCheck(work_tree)
        self.started.append(check)
        return check

    def running(self) -> list[FakeCheck]:
        """The checks started and not closed, in the order they started."""
        return [check for check in self.started if not check.closed]

    def work_trees(self) -> list[str]:
        """The work tree of each check started, in the order they started."""
        return [check.work_tree for check in self.started]


def no_repos() -> WorkspaceRepos:
    """Workspace repos in which no window is in a repository."""
    return WorkspaceRepos(WindowReportStore(), FakeRepoFiles(), None)


@dataclass(frozen=True)
class WindowRef:
    """A kitty Window as old watcher tests hand it over: an id and nothing else to read."""

    id: int


@dataclass
class FakeChild:
    """A window's child process: the test process itself, so its directory is the test's."""

    child_fd: int | None = None
    pid: int | None = field(default_factory=os.getpid)


@dataclass
class FakeKittyWindow:
    id: int
    created_in_session_name: str = ""
    user_vars: dict[str, str] = field(default_factory=dict[str, str])
    last_focused_at: float = 0.0
    child: FakeChild = field(default_factory=FakeChild)
    os_window_id: int = 0
    program_status: Sequence[Mapping[str, object]] = ()
    """Its program status records, each kitty's `Record.as_dict`: `ls` lists them, the Agent table is told them."""
    tab: object = field(default=None, compare=False, repr=False)
    """The tab `tabref()` gives: a FakeKittyTab (kitty_tab sets it), None for none, or a moved kitty's tab."""

    def tabref(self) -> object:
        return self.tab


@dataclass
class FakeGroup:
    id: int
    windows: list[FakeKittyWindow]


@dataclass
class FakeWindowList:
    groups: list[FakeGroup]
    active_main_group: FakeGroup | None
    tab_docks: list[FakeGroup] = field(default_factory=list[FakeGroup])
    """The groups docked to the tab; `ls` lists them after the layout's groups, marked `dock`."""

    def iter_tab_windows(self) -> Iterator[FakeKittyWindow]:
        """Every window of the tab, its docks included; the OS window's docks are not in this list."""
        for group in (*self.groups, *self.tab_docks):
            yield from group.windows


@dataclass
class FakeLayout:
    name: str


@dataclass
class FakeKittyTab:
    id: int
    name: str
    current_layout: FakeLayout
    enabled_layouts: list[str]
    windows: FakeWindowList
    layout_state: dict[str, object]
    title: str = ""
    """Its active window's title, which kitty shows for a tab the user gave no name."""

    def serialize_layout_state_for_session(self) -> dict[str, object]:
        return self.layout_state


@dataclass
class FakeTabManager:
    tabs: list[FakeKittyTab]
    active_tab: FakeKittyTab | None
    os_window_docks: list[FakeGroup] = field(default_factory=list[FakeGroup])
    """The groups docked to the OS window; `ls` lists them with its active tab, marked `dock`."""


@dataclass
class FakeKittyBoss:
    """kitty's Boss as the snapshot pass reads it: its OS windows' tab managers and an in-process `ls`."""

    os_window_map: dict[int, FakeTabManager]
    active_tab_manager: FakeTabManager | None = None
    actions: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        if args == ("ls",):
            return json.dumps(self.ls_tree())
        self.actions.append(args)
        match args:
            case ("set-user-vars", match, assignment) if match.startswith("--match="):
                self._set_user_var(match.removeprefix("--match="), assignment)
            case _:
                pass
        return None

    def _set_user_var(self, match: str, assignment: str) -> None:
        """`set-user-vars --match=id:N or id:M NAME=VALUE`, the one form the snapshot pass sends."""
        window_ids = {int(term.removeprefix("id:")) for term in match.split(" or ")}
        name, _, value = assignment.partition("=")
        for tab_manager in self.os_window_map.values():
            for tab in tab_manager.tabs:
                for group in tab.windows.groups:
                    for window in group.windows:
                        if window.id in window_ids:
                            window.user_vars[name] = value

    def ls_tree(self) -> list[dict[str, object]]:
        """`ls` of these objects, as kitty 0.51.1 sends it (the fields the readers use)."""
        return [
            {
                "id": os_window_id,
                "is_focused": tab_manager is self.active_tab_manager,
                "last_focused": tab_manager is self.active_tab_manager,
                "tabs": [
                    _ls_tab(tab, tab is tab_manager.active_tab, tab_manager.os_window_docks) for tab in tab_manager.tabs
                ],
            }
            for os_window_id, tab_manager in self.os_window_map.items()
        ]


def kitty_tab(
    tab_id: int, workspace: str, *window_ids: int, title: str = "", layout: str = "tall", active: int = 0
) -> FakeKittyTab:
    """A tab of `window_ids`, each its own group, created in the Workspace `workspace` ('' for none); `title` is the
    name the user gave it."""
    groups = [FakeGroup(window_id, [FakeKittyWindow(window_id, workspace)]) for window_id in window_ids]
    state: dict[str, object] = {"class": layout.title(), "all_windows": {"window_groups": list(window_ids)}}
    tab = FakeKittyTab(
        id=tab_id,
        name=title,
        current_layout=FakeLayout(layout),
        enabled_layouts=["tall", "stack"],
        windows=FakeWindowList(groups, groups[active] if groups else None),
        layout_state=state,
    )
    for group in groups:
        for window in group.windows:
            window.tab = tab
    return tab


def kitty_boss(*os_windows: list[FakeKittyTab]) -> FakeKittyBoss:
    """kitty with one OS window per entry, each acting on its first tab; kitty acts on the first OS window."""
    tab_managers = [FakeTabManager(tabs, tabs[0] if tabs else None) for tabs in os_windows]
    return FakeKittyBoss(
        dict(enumerate(tab_managers, start=1)), active_tab_manager=tab_managers[0] if tab_managers else None
    )


def dock_sidebar(tab_manager: FakeTabManager, window_id: int) -> None:
    """Dock the Sidebar to the OS window of `tab_manager` as window `window_id`, as sidebar_dock does."""
    sidebar = FakeKittyWindow(window_id, user_vars={SIDEBAR_VAR: "1", SESSION_SKIP_VAR: "1"})
    tab_manager.os_window_docks.append(FakeGroup(window_id, [sidebar]))


@dataclass
class FakeMainLoop:
    """kitty's main loop: one-shot timers that fire when the test moves the clock past them."""

    clock: FakeClock = field(default_factory=FakeClock)
    timers: list[tuple[float, Callable[[], None]]] = field(default_factory=list[tuple[float, Callable[[], None]]])

    def arm(self, delay_s: float, fire: Callable[[], None]) -> None:
        self.timers.append((self.clock.now + delay_s, fire))

    def advance(self, seconds: float) -> None:
        """Move the clock on by `seconds`, firing each timer that falls due at its time, in order."""
        end = self.clock.now + seconds
        while due := [timer for timer in self.timers if timer[0] <= end]:
            timer = min(due, key=lambda timer: timer[0])
            self.timers.remove(timer)
            self.clock.now = timer[0]
            timer[1]()
        self.clock.now = end


def _ls_tab(tab: FakeKittyTab, is_active: bool, os_window_docks: list[FakeGroup]) -> dict[str, object]:
    active = tab.windows.active_main_group
    docks = [(dock, "tab") for dock in tab.windows.tab_docks]
    docks += [(dock, "os-window") for dock in os_window_docks] if is_active else []
    return {
        "id": tab.id,
        "is_focused": is_active,
        "is_active": is_active,
        "title": tab.name or "sh",
        "title_overridden": bool(tab.name),
        "layout": tab.current_layout.name,
        "layout_state": tab.layout_state,
        "enabled_layouts": tab.enabled_layouts,
        "windows": [
            {
                "id": window.id,
                "pid": window.child.pid,
                "is_focused": False,
                "is_active": group is active,
                "session_name": window.created_in_session_name,
                "user_vars": window.user_vars,
                "cwd": _proc_cwd(window.child.pid),
                "last_focused_at": window.last_focused_at,
                "foreground_processes": _foreground_processes(window.child),
                "program_status": list(window.program_status),
            }
            for group in [*tab.windows.groups, *(dock for dock, _ in docks)]
            for window in group.windows
        ],
        "groups": [{"id": group.id, "windows": [window.id for window in group.windows]} for group in tab.windows.groups]
        + [
            {
                "id": dock.id,
                "windows": [window.id for window in dock.windows],
                "dock": {"edge": "left", "size": "24", "focusable": False, "scope": scope},
            }
            for dock, scope in docks
        ],
    }


def _foreground_processes(child: FakeChild) -> list[dict[str, object]]:
    """The window's foreground processes as kitty's `ls` reports them, read from /proc like kitty.

    A child with a terminal (`child_fd`) lists, as kitty does, every process
    of the terminal's foreground process group (`tcgetpgrp`), found by
    asking every process of the system; none when the terminal is gone.
    Without one, the child process stands for that group: the child first,
    then every other process of its group. The test process, every window's
    default child, stands for a shell at its prompt and is listed alone: its
    group is the test runner's.
    """
    processes: list[dict[str, object]] = []
    for process in _listed_processes(child):
        try:
            raw = Path(f"/proc/{process}/cmdline").read_bytes()
        except OSError:
            continue
        if cmdline := [os.fsdecode(arg) for arg in raw.split(b"\0")[:-1]]:
            processes.append({"pid": process, "cmdline": cmdline, "cwd": _proc_cwd(process)})
    return processes


def _listed_processes(child: FakeChild) -> list[int]:
    """The processes `_foreground_processes` lists for `child`, in kitty's order."""
    if child.child_fd is not None:
        try:
            return _group_members(os.tcgetpgrp(child.child_fd))
        except OSError:
            return []
    pid = child.pid
    if pid is None:
        return []
    if pid == os.getpid():
        return [pid]
    try:
        group = os.getpgid(pid)
    except OSError:
        return [pid]
    return [pid, *(other for other in _group_members(group) if other != pid)]


def _group_members(group: int) -> list[int]:
    """Every process in process group `group`."""
    members: list[int] = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            with suppress(OSError):  # a process that just ended
                if os.getpgid(int(entry)) == group:
                    members.append(int(entry))
    return members


def _proc_cwd(pid: int | None) -> str:
    """The directory of the window's child process, as kitty's `ls` reports it; the test's when it has none."""
    try:
        return os.getcwd() if pid is None else os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return os.getcwd()
