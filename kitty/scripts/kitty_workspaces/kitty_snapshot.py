"""Snapshot reader: one OS window of kitty's `ls` tree as the Workspace model sees it. Pure, no I/O.

kitty records a session on tabs and windows, but `ls` reports it only on
windows (`session_name`, '' outside any), so a tab's Workspace is read off its
windows. Docks (the Sidebar among them) sit among the windows of the tab
hosting them but never decide its Workspace. The Sidebar is the window
carrying the user var SIDEBAR_VAR.

`ls` also lists each window's program status records (kitty 0.51.1
`Window.as_dict`), the same list kitty tells the watcher, so the snapshot
carries the Agent entries the row step makes from the Agent table: each
window's most urgent record (kitty_workspaces_agents.most_urgent), windows
docked to the OS window left out, as the row step leaves them out
(ls_reader, kitty_objects). Its rows then fold them into the same agent
mark (domain.workspace_rows).
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Final

from kitty_remote.tree import (
    OSWindow,
    Tab,
    Window,
    dock_window_ids,
    focused_os_window,
    os_window_dock_ids,
    windows,
)
from kitty_workspaces_agents import most_urgent

from kitty_workspaces.agent_state import AgentEntry, window_entry
from kitty_workspaces.domain import OpenWorkspaces, OSWindowSnapshot, TabSnapshot

SIDEBAR_VAR: Final = "kitty_sidebar"


def os_window_snapshot(tree: Sequence[OSWindow], *, window_id: int | None) -> OSWindowSnapshot | None:
    """The OS window containing `window_id` if given, else the focused one, else the last focused one."""
    os_window = _containing(tree, window_id) if window_id is not None else focused_os_window(tree)
    if os_window is None:
        return None
    tabs = os_window["tabs"]
    workspaces = [_tab_workspace(tab) for tab in tabs]
    sidebar = next((window for window in windows([os_window]) if _is_sidebar(window)), None)
    return OSWindowSnapshot(
        tabs=tuple(TabSnapshot(workspace) for workspace in workspaces),
        active_workspace=next((ws for tab, ws in zip(tabs, workspaces, strict=True) if tab["is_active"]), None),
        sidebar_window_id=None if sidebar is None else sidebar["id"],
        # `ls` marks focused only a tab's active window, and only in the focused OS window (tabs.py `list_windows`).
        sidebar_focused=sidebar is not None and sidebar["is_focused"],
        agents=tuple(_agents(tabs, workspaces)),
    )


def sidebar_window_ids(tree: Sequence[OSWindow]) -> tuple[int, ...]:
    """Every Sidebar in `tree`; kitty normally has at most one."""
    return tuple(window["id"] for window in windows(tree) if _is_sidebar(window))


def open_workspaces(tree: Sequence[OSWindow]) -> OpenWorkspaces:
    """The Workspaces with a tab in any OS window of `tree`, and the active one of the OS window kitty acts on."""
    acting = focused_os_window(tree)
    tabs = () if acting is None else acting["tabs"]
    return OpenWorkspaces(
        names=frozenset(
            workspace for os_window in tree for tab in os_window["tabs"] if (workspace := _tab_workspace(tab))
        ),
        active=next((_tab_workspace(tab) for tab in tabs if tab["is_active"]), None),
    )


def _is_sidebar(window: Window) -> bool:
    return window["user_vars"].get(SIDEBAR_VAR) == "1"


def _tab_workspace(tab: Tab) -> str | None:
    """Its active window's session, else the first session among its windows; docks excluded."""
    docks = dock_window_ids(tab)
    candidates = sorted(
        (window for window in tab["windows"] if window["id"] not in docks), key=lambda w: not w["is_active"]
    )
    return next((window["session_name"] for window in candidates if window["session_name"]), None)


def _agents(tabs: Sequence[Tab], workspaces: Sequence[str | None]) -> Iterator[AgentEntry]:
    """The Agent entry of each window of `tabs` in a Workspace (`workspaces`, one per tab) holding a record; those
    docked to the OS window left out."""
    for tab, workspace in zip(tabs, workspaces, strict=True):
        if workspace is None:
            continue
        os_window_docks = os_window_dock_ids(tab)
        for window in tab["windows"]:
            records = window.get("program_status")
            if records is None or window["id"] in os_window_docks:
                continue
            record = most_urgent(records, _left_out)
            if record is not None:
                yield window_entry(window["id"], record, tab["id"], workspace)


def _left_out(reason: str) -> None:
    """A record the Sidebar cannot read is left out of its rows, unsaid: kitty tells the watcher the same list, whose
    Agent table says why on kitty's stderr (kitty_workspaces_agents), and the Sidebar's own stderr is its screen."""


def _containing(tree: Sequence[OSWindow], window_id: int) -> OSWindow | None:
    return next((os_window for os_window in tree if any(w["id"] == window_id for w in windows([os_window]))), None)
