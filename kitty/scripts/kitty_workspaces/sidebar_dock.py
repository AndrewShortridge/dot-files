"""Sidebar placement: one Sidebar per kitty process, docked to the left of the OS window it was last asked into.

Asked for in an OS window without it, the Sidebar moves there: it is closed
wherever else it is and docked anew in the OS window kitty acts on.
"""

from __future__ import annotations

from kitty_workspaces.ports import Workspaces


def show(workspaces: Workspaces) -> None:
    """Dock the Sidebar to the OS window kitty acts on unless kitty already has one anywhere."""
    if not workspaces.sidebar_window_ids():
        workspaces.dock_sidebar()


def toggle(workspaces: Workspaces) -> None:
    """Hide the Sidebar when this OS window has it; else move it here."""
    shown_here = _sidebar_here(workspaces) is not None
    _close_all(workspaces)
    if not shown_here:
        workspaces.dock_sidebar()


def move_here(workspaces: Workspaces) -> int:
    """The Sidebar of the OS window kitty acts on, moved here first when it is elsewhere or hidden."""
    sidebar = _sidebar_here(workspaces)
    if sidebar is not None:
        return sidebar
    _close_all(workspaces)
    workspaces.dock_sidebar()
    sidebar = _sidebar_here(workspaces)
    if sidebar is None:
        raise RuntimeError("kitty did not dock the Sidebar in the OS window it acts on")
    return sidebar


def _sidebar_here(workspaces: Workspaces) -> int | None:
    here = workspaces.os_window(None)
    return None if here is None else here.sidebar_window_id


def _close_all(workspaces: Workspaces) -> None:
    for window_id in workspaces.sidebar_window_ids():
        workspaces.close_window(window_id)
