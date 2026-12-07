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
`Tab.id`/`name`/`current_layout.name`/
`enabled_layouts`/`windows`/`serialize_layout_state_for_session()`,
`WindowList.groups`/`active_main_group`, `WindowGroup.windows`, and
`Window.id`/`created_in_session_name`/`user_vars`/`last_focused_at`/
`child.child_fd`/`child.pid`; for Workspace recency, the focused window's
`Window.tabref()`; plus, at load, `Boss.args`, kitty.conf's
`startup_session`, `kitty.main.is_panel_kitten` and the main-loop timer. It
checks the type of everything it reads; when a kitty upgrade moves any of
it, it raises KittyInternalsChanged after writing the reason to kitty's
stderr, and the pass falls back to `ls` (ls_reader).
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from operator import methodcaller
from pathlib import Path
from typing import Final, Protocol, cast

from kitty_workspaces.change_tracker import ArmTimer
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_read import KittyRead, TabRead, WindowReports
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR
from kitty_workspaces.main_kitty import StartupFacts
from kitty_workspaces.snapshot_writer import LASTING_TAB_ID_VAR, TabCapture, WindowCapture

SESSION_SKIP_VAR: Final = "ksession_skip"
"""Windows carrying this user var are left out of saved sessions, snapshots included (see adapter)."""
_MISSING: Final = object()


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


def internals_changed(reason: str) -> KittyInternalsChanged:
    message = (
        f"kitty_workspaces.kitty_objects: kitty's tab and window internals changed ({reason}); "
        "Workspace snapshots fall back to `ls` until this module is updated"
    )
    print(message, file=sys.stderr)
    return KittyInternalsChanged(message)


def focused_workspace(window: object) -> str | None:
    """The Workspace of the tab holding the kitty Window `window`, read as a pass reads a tab's; None for none."""
    try:
        tab = _call(window, "tabref")
        if tab is None:
            return None
        window_list = _attr(tab, "windows")
        groups = _groups(window_list)
        active_group = _attr(window_list, "active_main_group")
        active_index = next((index for index, group in enumerate(groups) if group is active_group), -1)
        return _tab_workspace([_windows(group) for group in groups], active_index)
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
    )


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
        cwd=_foreground_cwd(child) if cwd is None else cwd,
        cmdline=reports.cmdline(window_id, lambda: _foreground_argv(child)),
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


def _foreground_cwd(child: object) -> str:
    """The directory of the process in the foreground of the window's terminal, else of its first process; else ''."""
    for candidate in _foreground_pids(child):
        try:
            return os.readlink(f"/proc/{candidate()}/cwd")
        except OSError:
            continue
    return ""


def _foreground_argv(child: object) -> tuple[str, ...] | None:
    """The command line of the process in the foreground of the window's terminal, else of its first process."""
    for candidate in _foreground_pids(child):
        try:
            raw = Path(f"/proc/{candidate()}/cmdline").read_bytes()
        except OSError:
            continue
        return tuple(os.fsdecode(arg) for arg in raw.split(b"\0")[:-1]) or None
    return None


def _tab_workspace(windows: Sequence[Sequence[object]], active_index: int) -> str | None:
    """Its active group's session, else the first session among its windows (as kitty_snapshot reads `ls`)."""
    ordered = [*windows[active_index : active_index + 1], *windows] if active_index >= 0 else list(windows)
    for group in ordered:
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
