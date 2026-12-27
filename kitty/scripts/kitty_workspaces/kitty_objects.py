"""Kitty object reader: the snapshot pass's read of kitty's own tab and window objects. In-process only.

kitty's public reads cost too much for a pass after every burst of changes:
an in-process `ls` takes 14.7 ms of kitty's main thread at 21 windows and
19.5 ms at 41, mostly finding each window's foreground processes in /proc
(ADR-0002). This module reads kitty's objects instead, and touches the
system only for a window of a changed Workspace that never reported its
directory or command through shell integration: its foreground process
group from its terminal (`tcgetpgrp`), then that process's
`/proc/<pid>/cwd` and `/proc/<pid>/cmdline`.

It is the one module reading private kitty attributes for Workspace
snapshots (kitty 0.51.1): `Boss.os_window_map`, `Boss.active_tab_manager`,
`TabManager.tabs`/`active_tab`/`os_window_docks` (where the Sidebar is),
`Tab.id`/`name`/`title`/`current_layout.name`/
`enabled_layouts`/`windows`/`serialize_layout_state_for_session()`,
`WindowList.groups`/`active_main_group`/`iter_tab_windows()` (the last
for the row step's agent marks and the waiting notification),
`WindowGroup.windows`, and
`Window.id`/`created_in_session_name`/`user_vars`/`last_focused_at`/
`child.child_fd`/`child.pid`; for Workspace recency and the waiting
notification, a window's `Window.tabref()` (`Tab.title` and `Tab.id` for
the latter only); plus, at load, `Boss.args`, kitty.conf's
`startup_session`, `kitty.main.is_panel_kitten` and the main-loop timer. It
checks the type of everything it reads; when a kitty upgrade moves any of
it, it raises KittyInternalsChanged after writing the reason to kitty's
stderr, and the pass falls back to `ls` (ls_reader).

For the dirty check (git_status_check) it tells when a child of kitty's
process ends (`exit_watch`), the way kitty's own
`Boss.run_background_process` learns it: kitty reaps every child of its
process on its I/O thread, and calls back on its main thread the pids put in
`Boss.background_process_death_notify_map` and handed to
`fast_data_types.monitor_pid`. When those moved, no dirty check runs.

For the Sidebar's Workspace repos it also tells where each tab's active
window is (`TabRead.active_window`, `window_place`): its directory read as
above, its foreground process group, and whether it runs ssh. kitty's own
`Window.child_is_remote` answers that by listing every process of the
system to find the foreground group's (11.4 ms at 545 processes, measured
2026-12-08). This module applies kitty's rule (`kitty_read.runs_ssh`) to
the group's processes found by walking down from the shell that started
the job (`_GroupWalk`) instead. That shell is the group leader's parent,
when it is in the leader's session: every member of a pipeline is its
child, so the members after the first are siblings of the leader, not
below it. kitty starts each window's first process in a session of its
own, so the walk never climbs to kitty. For each process it reads
`/proc/<pid>/stat` (its parent, group, session and thread count),
`cmdline` for a member of the group, and the `children` of every one of
its threads, since a child forked by another thread is listed only there.
Measured 2026-12-08 at load 19: 50 µs for a shell, 1 ms for an `omp` of 90
threads; starting at the job's shell adds one read for the shell and one
for each of its children. A process of another group is not descended
into, so a group member reparented away from the job shell's tree is not
seen; when the leader has exited, the walk starts from the window's first
process, so a pipeline of a nested shell whose leader has exited is
missed. A walk needing more than _WALK_READS reads answers remote: a
branch line wrongly hidden is safer than a remote directory read on the
local disk. The Workspace repos cache the answer per foreground group and
directory (workspace_repos).

The Agent picker (pickers.agents) reads a window's foreground command line
the same way (`foreground_argv`, from kitty's `child.child_fd` and
`child.pid`) to find coding agents at rest, when it opens.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import suppress
from operator import methodcaller
from pathlib import Path
from typing import Final, NamedTuple, Protocol, cast

from kitty_workspaces.change_tracker import ArmTimer
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.git_status_check import WatchExit
from kitty_workspaces.kitty_read import (
    KittyRead,
    TabRead,
    WindowPlace,
    WindowReports,
    WindowTab,
    active_first,
    focused_last,
    runs_ssh,
)
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR
from kitty_workspaces.main_kitty import StartupFacts
from kitty_workspaces.snapshot_writer import LASTING_TAB_ID_VAR, TabCapture, WindowCapture

SESSION_SKIP_VAR: Final = "ksession_skip"
"""Windows carrying this user var are left out of saved sessions, snapshots included (see adapter)."""
_MISSING: Final = object()
_PROC_HEAD_BYTES: Final = 4096
"""What the ssh check reads of a /proc file: its `stat`, a command line's first words, a thread's few children."""
_WALK_READS: Final = 512
"""The most /proc reads one ssh check makes: 5-12 µs each (idle to load 19), so at most 3-6 ms, once per foreground group
and directory. A shell takes 3, an `omp` of 90 threads about 95. Past it, the window counts as remote."""
_STAT_PARENT: Final = 1
"""Index of the parent process among the `/proc/<pid>/stat` fields after the command name's closing `)`."""
_STAT_GROUP: Final = 2
"""Index of the process group among the same fields."""
_STAT_SESSION: Final = 3
"""Index of the session among the same fields."""
_STAT_THREADS: Final = 17
"""Index of the thread count among the same fields."""


class KittyWindowRef(Protocol):
    """A kitty Window as a watcher receives it."""

    @property
    def id(self) -> int: ...


class KittyObjectReader:
    """Reads the tabs of every OS window of the kitty `boss` (kitty's Boss)."""

    def __init__(self, boss: object) -> None:
        self._boss = boss

    def read(self) -> KittyRead:
        try:
            return _read(self._boss)
        except (AttributeError, TypeError, ValueError) as error:
            raise internals_changed(str(error)) from error

    def sidebar_tabs(self) -> tuple[TabRead, ...] | None:
        """The tabs of the Sidebar's OS window, reading no other OS window; None when kitty has no Sidebar."""
        try:
            tab_managers = _tab_managers(self._boss)
            holder = next((tab_manager for tab_manager in tab_managers if _holds_sidebar(tab_manager)), None)
            return None if holder is None else _read_os_window(holder)
        except (AttributeError, TypeError, ValueError) as error:
            raise internals_changed(str(error)) from error


def internals_changed(
    reason: str, consequence: str = "Workspace snapshots fall back to `ls` until this module is updated"
) -> KittyInternalsChanged:
    message = f"kitty_workspaces.kitty_objects: kitty's tab and window internals changed ({reason}); {consequence}"
    print(message, file=sys.stderr)
    return KittyInternalsChanged(message)


def focused_workspace(window: object) -> str | None:
    """The Workspace of the tab holding the kitty Window `window`, read as a pass reads a tab's; None for none."""
    try:
        tab = _call(window, "tabref")
        return None if tab is None else _window_list_workspace(_attr(tab, "windows"))
    except (AttributeError, TypeError, ValueError) as error:
        raise internals_changed(str(error)) from error


def window_tab(window: object, consequence: str) -> WindowTab:
    """The tab holding the kitty Window `window`: its Workspace as `focused_workspace` reads it, none for a window in an
    OS-window dock (as for the marks), its title as kitty shows it, and its id.

    KittyInternalsChanged, said on kitty's stderr with `consequence`, when kitty's tab internals moved.
    """
    try:
        tab = _call(window, "tabref")
        if tab is None:
            return WindowTab(None, "", 0)
        title = _str(_attr(tab, "name"), "tab name") or _str(_attr(tab, "title"), "tab title")
        tab_id = _int(_attr(tab, "id"), "tab id")
        window_list = _attr(tab, "windows")
        # An OS-window dock is parked in its host tab's window list but is not one of the tab's windows.
        of_tab = any(member is window for member in _iter_tab_windows(window_list))
        return WindowTab(_window_list_workspace(window_list) if of_tab else None, title, tab_id)
    except (AttributeError, TypeError, ValueError) as error:
        raise internals_changed(str(error), consequence) from error


def _window_list_workspace(window_list: object) -> str | None:
    """The Workspace of the tab whose window list (`Tab.windows`) is `window_list`."""
    groups = _groups(window_list)
    active_group = _attr(window_list, "active_main_group")
    active_index = next((index for index, group in enumerate(groups) if group is active_group), -1)
    return _tab_workspace([_windows(group) for group in groups], active_index)


def window_place(window: object) -> WindowPlace:
    """Where the kitty Window `window` is, as a watcher event hands it over; its own focus time only."""
    try:
        return _place(window, _float(_attr(window, "last_focused_at"), "last_focused_at"))
    except (AttributeError, TypeError, ValueError) as error:
        raise internals_changed(str(error)) from error


def startup_facts(boss: object) -> StartupFacts:
    """How this kitty was started: panel kitty, `--session` (or kitty.conf's `startup_session`), program."""
    try:
        is_panel = _call(importlib.import_module("kitty.main"), "is_panel_kitten")
        options = _call(importlib.import_module("kitty.fast_data_types"), "get_options")
        args = _attr(boss, "args")
        session = _attr(args, "session") or _attr(options, "startup_session") or ""
        program = _items(_attr(args, "args"), "args")
        if not isinstance(is_panel, bool) or not isinstance(session, str):
            raise TypeError(f"kitty's panel flag or session is {is_panel!r}, {session!r}")
        return StartupFacts(is_panel=is_panel, session=session, program=tuple(str(arg) for arg in program))
    except (AttributeError, TypeError, ImportError) as error:
        raise internals_changed(str(error)) from error


def main_loop_timer() -> ArmTimer:
    """Arms one-shot timers on kitty's main loop."""
    fast_data_types = importlib.import_module("kitty.fast_data_types")

    def arm(delay_s: float, fire: Callable[[], None]) -> None:
        # kitty.fast_data_types.add_timer(callback(timer_id), interval_s, repeats) -> timer_id
        def fired(_timer_id: int | None) -> None:
            fire()

        methodcaller("add_timer", fired, delay_s, False)(fast_data_types)

    return arm


def exit_watch(boss: object) -> WatchExit:
    """Tells the wait status of a child of the kitty `boss` once it ends, on kitty's main thread.

    KittyInternalsChanged, written to kitty's stderr, when kitty's death notifications moved.
    """
    try:
        notify_map = _attr(boss, "background_process_death_notify_map")
        fast_data_types = importlib.import_module("kitty.fast_data_types")
        monitor_pid = _attr(fast_data_types, "monitor_pid")
        if not isinstance(notify_map, dict):
            raise TypeError("Boss.background_process_death_notify_map is no dict")
        if not callable(monitor_pid):
            raise TypeError("kitty.fast_data_types.monitor_pid is no function")
    except (AttributeError, TypeError, ImportError) as error:
        raise internals_changed(str(error), "the Sidebar shows no dirty mark until this module is updated") from error
    # kitty's Boss.on_monitored_pid_death pops the pid's entry and calls it with (wait status, None).
    notify = cast("dict[int, Callable[[int, Exception | None], None]]", notify_map)

    def watch(pid: int, exited: Callable[[int], None]) -> None:
        def died(status: int, _error: Exception | None) -> None:
            exited(status)

        notify[pid] = died
        methodcaller("monitor_pid", pid)(fast_data_types)

    return watch


def _read(boss: object) -> KittyRead:
    active = _attr(boss, "active_tab_manager")
    tab_managers = _tab_managers(boss)
    os_windows = tuple(_read_os_window(tab_manager) for tab_manager in tab_managers)
    active_index = next((index for index, tm in enumerate(tab_managers) if tm is active), -1)
    sidebar_index = next((index for index, tm in enumerate(tab_managers) if _holds_sidebar(tm)), -1)
    return KittyRead(os_windows=os_windows, active_os_window=active_index, sidebar_os_window=sidebar_index)


def _tab_managers(boss: object) -> list[object]:
    return list(_mapping(_attr(boss, "os_window_map"), "os_window_map").values())


def _holds_sidebar(tab_manager: object) -> bool:
    """Whether the OS window's docks hold the Sidebar: kitty docks it to the OS window (adapter.LAUNCH_ARGS)."""
    docks = _items(_attr(tab_manager, "os_window_docks"), "OS window docks")
    return any(
        _mapping(_attr(window, "user_vars"), "user vars").get(SIDEBAR_VAR) == "1"
        for group in docks
        for window in _windows(group)
    )


def _read_os_window(tab_manager: object) -> tuple[TabRead, ...]:
    active_tab = _attr(tab_manager, "active_tab")
    return tuple(_read_tab(tab, is_active=tab is active_tab) for tab in _items(_attr(tab_manager, "tabs"), "tabs"))


def _read_tab(tab: object, *, is_active: bool) -> TabRead:
    window_list = _attr(tab, "windows")
    groups = _groups(window_list)
    windows = [_windows(group) for group in groups]
    active_group = _attr(window_list, "active_main_group")
    active_index = next((index for index, group in enumerate(groups) if group is active_group), -1)
    title = _str(_attr(tab, "name"), "tab name")
    return TabRead(
        tab_id=_int(_attr(tab, "id"), "tab id"),
        workspace=_tab_workspace(windows, active_index),
        title=title or None,
        layout=_layout_name(tab),
        groups=tuple(tuple(_int(_attr(window, "id"), "window id") for window in group) for group in windows),
        active_group=active_index,
        is_active=is_active,
        capture=lambda reports: _capture(tab, reports),
        window_tab_ids=tuple(_lasting_tab_id(window) for group in windows for window in group),
        active_window=lambda: _active_window(windows, active_index),
        tab_windows=lambda: _tab_windows(window_list),
    )


def _tab_windows(window_list: object) -> tuple[int, ...]:
    """The ids of the tab's windows, docks included but the OS window's (kitty_read.TabRead.tab_windows)."""
    try:
        return tuple(_int(_attr(window, "id"), "window id") for window in _iter_tab_windows(window_list))
    except (AttributeError, TypeError, ValueError) as error:
        raise internals_changed(str(error)) from error


def _iter_tab_windows(window_list: object) -> Iterable[object]:
    """`WindowList.iter_tab_windows()`: the tab's windows, its tab docks included but not its OS window's."""
    windows = _call(window_list, "iter_tab_windows")
    if not isinstance(windows, Iterable):
        raise TypeError(f"iter_tab_windows() gave {type(windows).__name__}, not an iterable")
    return cast("Iterable[object]", windows)


def _active_window(windows: Sequence[Sequence[object]], active_index: int) -> WindowPlace | None:
    """The tab's active window (kitty_read.focused_last); `windows` are each group's windows, as the tab's read found them."""
    try:
        found = focused_last(
            windows, active_index, lambda window: _float(_attr(window, "last_focused_at"), "last_focused_at")
        )
        return None if found is None else _place(*found)
    except (AttributeError, TypeError, ValueError) as error:
        raise internals_changed(str(error)) from error


def _place(window: object, focused_at: float) -> WindowPlace:
    """Where `window` is; its processes are read only when asked, as only one window per Workspace ever is."""
    return WindowPlace(
        window_id=_int(_attr(window, "id"), "window id"),
        last_focused_at=focused_at,
        system_directory=lambda: _foreground_cwd(_window_pids(window)),
        is_remote=lambda: _runs_ssh(*_window_processes(window)),
        foreground_group=lambda: _foreground_group(*_window_processes(window)),
    )


def _window_pids(window: object) -> list[Callable[[], int]]:
    try:
        return _foreground_pids(_attr(window, "child"))
    except AttributeError as error:
        raise internals_changed(str(error)) from error


def _window_processes(window: object) -> tuple[int | None, int | None]:
    """The window's terminal and its first process: kitty's `child.child_fd` and `child.pid`, None for one it lacks."""
    try:
        child = _attr(window, "child")
        fd = _attr(child, "child_fd")
        pid = _attr(child, "pid")
    except AttributeError as error:
        raise internals_changed(str(error)) from error
    return (fd if isinstance(fd, int) else None, pid if isinstance(pid, int) else None)


def _capture(tab: object, reports: WindowReports) -> TabCapture:
    try:
        return _capture_tab(tab, reports)
    except (AttributeError, TypeError, ValueError) as error:
        raise internals_changed(str(error)) from error


def _capture_tab(tab: object, reports: WindowReports) -> TabCapture:
    window_list = _attr(tab, "windows")
    groups = _groups(window_list)
    active_group = _attr(window_list, "active_main_group")
    bases = [(group, _items(_attr(group, "windows"), "group windows")[0]) for group in groups]
    kept = [(group, window) for group, window in bases if not _skipped(window)]
    windows = tuple(_capture_window(window, reports) for _, window in kept)
    title = _str(_attr(tab, "name"), "tab name")
    focused = [
        _float(_attr(window, "last_focused_at"), "last_focused_at") for group in groups for window in _windows(group)
    ]
    return TabCapture(
        title=title or None,
        layout=_layout_name(tab),
        enabled_layouts=tuple(_str(name, "layout name") for name in _items(_attr(tab, "enabled_layouts"), "layouts")),
        layout_state=json.dumps(
            _mapping(_call(tab, "serialize_layout_state_for_session"), "layout state"), sort_keys=True
        ),
        windows=windows,
        active_window=next((index for index, (group, _) in enumerate(kept) if group is active_group), 0),
        last_focused_at=max(focused, default=0.0),
    )


def _capture_window(window: object, reports: WindowReports) -> WindowCapture:
    window_id = _int(_attr(window, "id"), "window id")
    cwd = reports.cwds.get(window_id)
    child = _attr(window, "child")
    return WindowCapture(
        window_id=window_id,
        cwd=_foreground_cwd(_foreground_pids(child)) if cwd is None else cwd,
        cmdline=reports.cmdline(window_id, lambda: foreground_argv(child)),
    )


def _foreground_pids(child: object) -> list[Callable[[], int]]:
    """The process in the foreground of the window's terminal, then its first process."""
    fd = _attr(child, "child_fd")
    pid = _attr(child, "pid")
    candidates: list[Callable[[], int]] = []
    if isinstance(fd, int):
        candidates.append(lambda: os.tcgetpgrp(fd))
    if isinstance(pid, int):
        candidates.append(lambda: pid)
    return candidates


def _foreground_cwd(pids: Sequence[Callable[[], int]]) -> str:
    """The directory of the process in the foreground of the window's terminal, else of its first process; else ''."""
    for candidate in pids:
        try:
            return os.readlink(f"/proc/{candidate()}/cwd")
        except OSError:
            continue
    return ""


def foreground_argv(child: object) -> tuple[str, ...] | None:
    """The command line of the process in the foreground of the terminal of kitty's `child` (a window's
    `kitty.child.Child`), else of its first process; None when neither can be read. Raises AttributeError when
    `child` has no `child_fd` or `pid`."""
    for candidate in _foreground_pids(child):
        try:
            return _proc_argv(candidate()) or None
        except OSError:
            continue
    return None


def _foreground_group(fd: int | None, pid: int | None) -> int | None:
    """The foreground process group of the terminal `fd`, else the group of process `pid`; None when neither is known."""
    if fd is not None:
        with suppress(OSError):
            return os.tcgetpgrp(fd)
    if pid is not None:
        with suppress(OSError):
            return _proc_stat(pid).group
    return None


def _runs_ssh(fd: int | None, pid: int | None) -> bool:
    """Whether ssh runs in the foreground of the terminal `fd` (else in the group of its first process `pid`).

    The group's processes are its members found walking down from the
    shell that started the job (the leader's parent, when in its session),
    or from `pid` once the leader has exited; a walk past _WALK_READS reads
    answers True.
    """
    group = _foreground_group(fd, pid)
    if group is None:
        return False
    try:
        return _GroupWalk(group).runs_ssh((group,) if pid in (None, group) else (group, pid))
    except _TooManyReads:
        return True


class _TooManyReads(Exception):
    """The ssh check read /proc _WALK_READS times without an answer."""


class _ProcStat(NamedTuple):
    """What the ssh check reads of a process's `/proc/<pid>/stat`."""

    parent: int
    group: int
    session: int
    threads: int


class _GroupWalk:
    """kitty's remote rule over the processes of process group `group` found below the job's shell, read from /proc."""

    def __init__(self, group: int) -> None:
        self._group = group
        self._reads = 0

    def runs_ssh(self, roots: Sequence[int]) -> bool:
        """Whether a process of the group below the shell that started the job of the first of `roots` still running is ssh.

        _TooManyReads once the walk reaches _WALK_READS reads.
        """
        for root in roots:
            try:
                stat = self._stat(root)
            except OSError:
                continue
            return self._below(*self._job_shell(root, stat))
        return False

    def _job_shell(self, root: int, stat: _ProcStat) -> tuple[int, _ProcStat]:
        """The shell that made the job: `root`'s parent when it is in `root`'s session, since every member of a pipeline
        is its child; else `root`."""
        if stat.parent > 0:
            with suppress(OSError):
                parent = self._stat(stat.parent)
                if parent.session == stat.session:
                    return stat.parent, parent
        return root, stat

    def _below(self, root: int, root_stat: _ProcStat) -> bool:
        """Whether `root` (read as `root_stat`), when in the walk's group, or a member below it is ssh."""
        seen = {root}
        pending = [(root, root_stat)]
        while pending:
            pid, stat = pending.pop()
            try:
                if stat.group == self._group and runs_ssh(self._argv(pid)):
                    return True
                children = [child for child in self._children(pid, stat.threads) if child not in seen]
            except OSError:  # it just ended
                continue
            seen.update(children)
            pending.extend(self._members(children))
        return False

    def _members(self, pids: Sequence[int]) -> list[tuple[int, _ProcStat]]:
        """Those of `pids` in the walk's group, with their stat."""
        members: list[tuple[int, _ProcStat]] = []
        for pid in pids:
            with suppress(OSError):
                stat = self._stat(pid)
                if stat.group == self._group:
                    members.append((pid, stat))
        return members

    def _argv(self, pid: int) -> tuple[str, ...]:
        """The first two words of process `pid`'s command line, all `runs_ssh` reads."""
        return tuple(os.fsdecode(arg) for arg in self._read(f"/proc/{pid}/cmdline").split(b"\0")[:2])

    def _children(self, pid: int, threads: int) -> list[int]:
        """The children of every thread of process `pid`: a child forked by a thread is listed under that thread only."""
        if threads == 1:
            tids = [pid]
        else:
            self._count()
            tids = [int(tid) for tid in os.listdir(f"/proc/{pid}/task")]
        children: list[int] = []
        for tid in tids:
            with suppress(OSError):  # a thread that just ended
                children.extend(int(child) for child in self._read(f"/proc/{pid}/task/{tid}/children").split())
        return children

    def _stat(self, pid: int) -> _ProcStat:
        self._count()
        return _proc_stat(pid)

    def _read(self, path: str) -> bytes:
        self._count()
        return _proc_head(path)

    def _count(self) -> None:
        self._reads += 1
        if self._reads > _WALK_READS:
            raise _TooManyReads(self._reads)


def _proc_stat(pid: int) -> _ProcStat:
    """The parent, group, session and thread count of process `pid`, from `/proc/<pid>/stat`; OSError when it is gone."""
    fields = _proc_head(f"/proc/{pid}/stat").rpartition(b")")[2].split()
    return _ProcStat(
        parent=int(fields[_STAT_PARENT]),
        group=int(fields[_STAT_GROUP]),
        session=int(fields[_STAT_SESSION]),
        threads=int(fields[_STAT_THREADS]),
    )


def _proc_head(path: str) -> bytes:
    """The start of the /proc file `path`, in one read: a third of what `Path.read_bytes` costs (5 µs against 15)."""
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    try:
        return os.read(fd, _PROC_HEAD_BYTES)
    finally:
        os.close(fd)


def _proc_argv(pid: int) -> tuple[str, ...]:
    """The command line of process `pid`; OSError when it is gone."""
    raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    return tuple(os.fsdecode(arg) for arg in raw.split(b"\0")[:-1])


def _tab_workspace(windows: Sequence[Sequence[object]], active_index: int) -> str | None:
    """Its active group's session, else the first session among its windows (as kitty_snapshot reads `ls`)."""
    for group in active_first(windows, active_index):
        for window in group:
            if session := _str(_attr(window, "created_in_session_name"), "session name"):
                return session
    return None


def _skipped(window: object) -> bool:
    return _mapping(_attr(window, "user_vars"), "user vars").get(SESSION_SKIP_VAR) == "1"


def _lasting_tab_id(window: object) -> str:
    return _str(_mapping(_attr(window, "user_vars"), "user vars").get(LASTING_TAB_ID_VAR, ""), "Lasting tab id")


def _layout_name(tab: object) -> str:
    return _str(_attr(_attr(tab, "current_layout"), "name"), "layout name")


def _groups(window_list: object) -> Sequence[object]:
    return _items(_attr(window_list, "groups"), "groups")


def _windows(group: object) -> Sequence[object]:
    return _items(_attr(group, "windows"), "group windows")


def _attr(obj: object, name: str) -> object:
    value = getattr(obj, name, _MISSING)
    if value is _MISSING:
        raise AttributeError(f"{type(obj).__name__} has no {name}")
    return value


def _call(obj: object, name: str) -> object:
    """`obj.name()`; AttributeError when it is missing, TypeError when it takes arguments or is no method."""
    result: object = methodcaller(name)(obj)
    return result


def _items(value: object, what: str) -> Sequence[object]:
    if not isinstance(value, (list, tuple)):
        raise TypeError(f"{what} is a {type(value).__name__}, not a list")
    return cast("Sequence[object]", value)


def _mapping(value: object, what: str) -> Mapping[object, object]:
    if not isinstance(value, dict):
        raise TypeError(f"{what} is a {type(value).__name__}, not a dict")
    return cast("Mapping[object, object]", value)


def _int(value: object, what: str) -> int:
    if not isinstance(value, int):
        raise TypeError(f"{what} is a {type(value).__name__}, not an int")
    return value


def _float(value: object, what: str) -> float:
    if not isinstance(value, (int, float)):
        raise TypeError(f"{what} is a {type(value).__name__}, not a number")
    return float(value)


def _str(value: object, what: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{what} is a {type(value).__name__}, not a str")
    return value
