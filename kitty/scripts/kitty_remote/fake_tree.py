"""Test builders: `ls` trees as kitty sends them, for every suite that reads one (see fake_kitty)."""

from __future__ import annotations

from kitty_remote.tree import Group, OSWindow, Tab, Window


def window(
    window_id: int, session: str = "", *, active: bool = False, user_vars: dict[str, str] | None = None
) -> Window:
    return {
        "id": window_id,
        "pid": 1000 + window_id,
        "is_focused": active,
        "is_active": active,
        "session_name": session,
        "user_vars": user_vars or {},
    }


def tab(tab_id: int, *windows: Window, active: bool = False, docks: tuple[Window, ...] = ()) -> Tab:
    """A tab of `windows`, each its own group, hosting the dock windows `docks` (listed after them, as kitty does)."""
    window_groups: list[Group] = [{"id": w["id"], "windows": [w["id"]]} for w in windows]
    dock_groups: list[Group] = [
        {
            "id": d["id"],
            "windows": [d["id"]],
            "dock": {"edge": "left", "size": "24", "focusable": False, "scope": "os-window"},
        }
        for d in docks
    ]
    groups = window_groups + dock_groups
    return {"id": tab_id, "is_focused": active, "is_active": active, "windows": [*windows, *docks], "groups": groups}


def os_window(os_window_id: int, *tabs: Tab, focused: bool = False, last_focused: bool = False) -> OSWindow:
    return {"id": os_window_id, "is_focused": focused, "last_focused": last_focused, "tabs": list(tabs)}
