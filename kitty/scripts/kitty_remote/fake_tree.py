"""Test builders: `ls` trees as kitty sends them, for every suite that reads one (see fake_kitty)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from kitty_remote.tree import Group, OSWindow, Tab, Window


def window(
    window_id: int,
    session: str = "",
    *,
    active: bool = False,
    user_vars: dict[str, str] | None = None,
    program_status: Sequence[Mapping[str, object]] | None = None,
) -> Window:
    """A window; with `program_status`, it lists those records, as kitty 0.51.1 does, and leaves the key out without."""
    listed: Window = {
        "id": window_id,
        "pid": 1000 + window_id,
        "is_focused": active,
        "is_active": active,
        "session_name": session,
        "user_vars": user_vars or {},
    }
    if program_status is not None:
        listed["program_status"] = list(program_status)
    return listed


def tab(
    tab_id: int,
    *windows: Window,
    active: bool = False,
    docks: tuple[Window, ...] = (),
    tab_docks: tuple[Window, ...] = (),
) -> Tab:
    """A tab of `windows`, each its own group, with the windows docked to it, `tab_docks`, and those docked to its OS
    window, `docks`, listed after them, as kitty does."""
    window_groups: list[Group] = [{"id": w["id"], "windows": [w["id"]]} for w in windows]
    dock_groups: list[Group] = [
        {
            "id": d["id"],
            "windows": [d["id"]],
            "dock": {"edge": "left", "size": "24", "focusable": False, "scope": scope},
        }
        for scope, scope_docks in (("tab", tab_docks), ("os-window", docks))
        for d in scope_docks
    ]
    groups = window_groups + dock_groups
    listed = [*windows, *tab_docks, *docks]
    return {"id": tab_id, "is_focused": active, "is_active": active, "windows": listed, "groups": groups}


def os_window(os_window_id: int, *tabs: Tab, focused: bool = False, last_focused: bool = False) -> OSWindow:
    return {"id": os_window_id, "is_focused": focused, "last_focused": last_focused, "tabs": list(tabs)}
