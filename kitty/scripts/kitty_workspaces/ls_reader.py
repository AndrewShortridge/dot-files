"""ls reader: the snapshot pass's read of kitty through one in-process `ls`, used when the kitty object reader cannot be.

When a kitty upgrade moves the internals kitty_objects reads, the pass keeps
working through kitty's public `ls` for as long as that kitty runs: the same
tabs, layouts and directories, at the cost of reading every window's
processes from /proc on each pass (14.7 ms of kitty's main thread at 21
windows, 19.5 ms at 41; ADR-0002). Each tab's Workspace comes from the
existing snapshot reader (kitty_snapshot), so both readers agree on it.

`ls` reports a window's directory as that of its first process, the shell,
which is where it comes back; a window's command line is that of its first
foreground process. Whether a window runs ssh is kitty's own rule on the
foreground processes `ls` lists (kitty_read.runs_ssh).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import cast

from kitty_remote.tree import OSWindow, Tab, Window, focused_os_window, os_window_dock_ids

from kitty_workspaces.kitty_objects import SESSION_SKIP_VAR, internals_changed
from kitty_workspaces.kitty_read import KittyRead, TabRead, WindowPlace, WindowReports, focused_last, runs_ssh
from kitty_workspaces.kitty_snapshot import os_window_snapshot, sidebar_window_ids
from kitty_workspaces.snapshot_writer import LASTING_TAB_ID_VAR, TabCapture, WindowCapture
from kitty_workspaces.transports import Transport


class LsReader:
    """Reads the tabs of every OS window of the kitty behind `transport`."""

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def read(self) -> KittyRead:
        return read_tree(self._transport.ls())

    def sidebar_tabs(self) -> tuple[TabRead, ...] | None:
        """The tabs of the Sidebar's OS window; None when kitty has no Sidebar."""
        return self.read().sidebar_tabs()


def read_tree(tree: Sequence[OSWindow]) -> KittyRead:
    """The read of kitty's `ls` tree."""
    try:
        os_windows = tuple(_read_os_window(os_window) for os_window in tree)
    except (KeyError, TypeError) as error:
        raise internals_changed(f"`ls` no longer reports {error}") from error
    active = focused_os_window(tree)
    return KittyRead(
        os_windows=os_windows,
        active_os_window=next((i for i, w in enumerate(tree) if w is active), -1),
        sidebar_os_window=next((i for i, w in enumerate(tree) if sidebar_window_ids([w])), -1),
    )


def _read_os_window(os_window: OSWindow) -> tuple[TabRead, ...]:
    first_window = next((window["id"] for tab in os_window["tabs"] for window in tab["windows"]), None)
    snapshot = None if first_window is None else os_window_snapshot([os_window], window_id=first_window)
    workspaces = [None] * len(os_window["tabs"]) if snapshot is None else [tab.workspace for tab in snapshot.tabs]
    return tuple(_read_tab(tab, workspace) for tab, workspace in zip(os_window["tabs"], workspaces, strict=True))


def _read_tab(tab: Tab, workspace: str | None) -> TabRead:
    groups = _layout_groups(tab)
    fields = _fields(tab)
    capture = _capture(tab, groups)
    tab_windows = _tab_windows(tab)
    return TabRead(
        tab_id=tab["id"],
        workspace=workspace,
        title=capture.title,
        layout=_str(fields["layout"]),
        groups=groups,
        active_group=_active_group(tab, groups),
        is_active=tab["is_active"],
        capture=lambda reports: _with_reports(capture, reports),
        window_tab_ids=_window_tab_ids(tab, groups),
        active_window=lambda: _active_window(tab, groups),
        tab_windows=lambda: tab_windows,
    )


def _tab_windows(tab: Tab) -> tuple[int, ...]:
    """The ids of the tab's windows but those of the OS-window docks, which `ls` lists with the tab showing them."""
    os_window_docks = os_window_dock_ids(tab)
    return tuple(window["id"] for window in tab["windows"] if window["id"] not in os_window_docks)


def _active_window(tab: Tab, groups: tuple[tuple[int, ...], ...]) -> WindowPlace | None:
    """The tab's active window (kitty_read.focused_last), as kitty_objects finds it."""
    try:
        by_id = {window["id"]: window for window in tab["windows"]}
        windows = [[by_id[window_id] for window_id in group] for group in groups]
        found = focused_last(
            windows, _active_group(tab, groups), lambda window: _number(_window_fields(window)["last_focused_at"])
        )
        return None if found is None else _place(*found)
    except (KeyError, TypeError) as error:
        raise internals_changed(f"`ls` no longer reports {error}") from error


def _place(window: Window, focused_at: float) -> WindowPlace:
    """Where `window` is; `ls` already applied kitty's own remote rule, so nothing is worth caching (no group)."""
    cwd = _str(_window_fields(window)["cwd"])
    processes = _list(_window_fields(window)["foreground_processes"])
    remote = any(runs_ssh(_process_argv(process)) for process in processes)
    return WindowPlace(
        window["id"], focused_at, system_directory=lambda: cwd, is_remote=lambda: remote, foreground_group=lambda: None
    )


def _window_tab_ids(tab: Tab, groups: tuple[tuple[int, ...], ...]) -> tuple[str, ...]:
    user_vars = {window["id"]: window["user_vars"] for window in tab["windows"]}
    return tuple(user_vars[window_id].get(LASTING_TAB_ID_VAR, "") for group in groups for window_id in group)


def _capture(tab: Tab, groups: tuple[tuple[int, ...], ...]) -> TabCapture:
    fields = _fields(tab)
    by_id = {window["id"]: window for window in tab["windows"]}
    bases = [(index, by_id[group[0]]) for index, group in enumerate(groups) if group]
    kept = [(index, window) for index, window in bases if window["user_vars"].get(SESSION_SKIP_VAR) != "1"]
    active_group = _active_group(tab, groups)
    layout_state = fields["layout_state"]
    if not isinstance(layout_state, dict):
        raise TypeError("layout_state")
    return TabCapture(
        title=_str(fields["title"]) if fields["title_overridden"] is True else None,
        layout=_str(fields["layout"]),
        enabled_layouts=tuple(_str(name) for name in _list(fields["enabled_layouts"])),
        layout_state=json.dumps(layout_state, sort_keys=True),
        windows=tuple(
            WindowCapture(
                window_id=window["id"], cwd=_str(_window_fields(window)["cwd"]), cmdline=_foreground_cmdline(window)
            )
            for _, window in kept
        ),
        active_window=next((position for position, (index, _) in enumerate(kept) if index == active_group), 0),
        last_focused_at=max(
            (_number(_window_fields(window)["last_focused_at"]) for window in tab["windows"]), default=0.0
        ),
    )


def _with_reports(capture: TabCapture, reports: WindowReports) -> TabCapture:
    return replace(capture, windows=tuple(_window_with_reports(window, reports) for window in capture.windows))


def _window_with_reports(window: WindowCapture, reports: WindowReports) -> WindowCapture:
    return replace(
        window,
        cwd=reports.cwds.get(window.window_id, window.cwd),
        cmdline=reports.cmdline(window.window_id, lambda: window.cmdline),
    )


def _foreground_cmdline(window: Window) -> tuple[str, ...] | None:
    """The command line of the window's first foreground process, as `ls` reports it; None when it has none."""
    processes = _list(_window_fields(window)["foreground_processes"])
    if not processes:
        return None
    return _process_argv(processes[0]) or None


def _process_argv(process: object) -> tuple[str, ...]:
    """The command line of a foreground process, as `ls` reports it."""
    return tuple(_str(arg) for arg in _list(_process(process)["cmdline"]))


def _process(value: object) -> Mapping[str, object]:
    """A foreground process as `ls` reports it."""
    if not isinstance(value, dict):
        raise TypeError("a foreground process")
    return cast("Mapping[str, object]", value)


def _layout_groups(tab: Tab) -> tuple[tuple[int, ...], ...]:
    """The window ids of each window group in layout order; `ls` lists the dock groups after them, marked `dock`."""
    return tuple(tuple(group["windows"]) for group in tab["groups"] if "dock" not in group)


def _active_group(tab: Tab, groups: tuple[tuple[int, ...], ...]) -> int:
    active = next((window["id"] for window in tab["windows"] if window["is_active"]), None)
    return next((index for index, group in enumerate(groups) if active in group), -1)


def _fields(tab: Tab) -> Mapping[str, object]:
    """Every field `ls` sends for the tab; the tree's Tab type names only those every caller reads."""
    return cast("Mapping[str, object]", tab)


def _window_fields(window: Window) -> Mapping[str, object]:
    return cast("Mapping[str, object]", window)


def _list(value: object) -> Sequence[object]:
    if not isinstance(value, list):
        raise TypeError("a list")
    return cast("Sequence[object]", value)


def _str(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("a string")
    return value


def _number(value: object) -> float:
    if not isinstance(value, (int, float)):
        raise TypeError("a number")
    return float(value)
