"""kitty's `ls` window tree: its shape (the fields in use) and the reads every caller shares. Pure, no I/O.

The shape follows kitty 0.51.1's kitty/window.py, tabs.py and boss.py
`list_os_windows`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import NotRequired, TypedDict, cast


class Window(TypedDict):
    id: int
    pid: int
    is_focused: bool
    is_active: bool
    session_name: str  # the session the window was created in; '' outside any
    user_vars: dict[str, str]
    # its program status records, each kitty's `Record.as_dict` (kitty_workspaces_agents reads them); absent in a
    # listing from a kitty that does not send them
    program_status: NotRequired[list[Mapping[str, object]]]


class Dock(TypedDict):
    edge: str
    size: str
    focusable: bool
    scope: str


class Group(TypedDict):
    """A window group of a tab (window_list.py `as_simple_dict`); docks are groups too, marked by `dock`."""

    id: int
    windows: list[int]
    dock: NotRequired[Dock]


class Tab(TypedDict):
    id: int
    is_focused: bool
    is_active: bool
    windows: list[Window]
    groups: list[Group]


class OSWindow(TypedDict):
    id: int
    is_focused: bool
    last_focused: bool
    tabs: list[Tab]


def parse_tree(text: str) -> list[OSWindow]:
    """The tree from `ls`'s JSON document, which kitty sends as a string."""
    return cast("list[OSWindow]", json.loads(text))


def windows(tree: Iterable[OSWindow]) -> Iterator[Window]:
    """Every window of every tab, docks included."""
    return (window for os_window in tree for tab in os_window["tabs"] for window in tab["windows"])


def dock_window_ids(tab: Tab) -> frozenset[int]:
    """The windows docked in `tab`: they sit among its windows but belong to no layout."""
    return frozenset(window_id for group in tab["groups"] if "dock" in group for window_id in group["windows"])


def os_window_dock_ids(tab: Tab) -> frozenset[int]:
    """The windows docked to the OS window showing `tab`: `ls` lists them with that tab, but they belong to none."""
    return frozenset(
        window_id
        for group in tab["groups"]
        if "dock" in group and group["dock"]["scope"] == "os-window"
        for window_id in group["windows"]
    )


def focused_os_window(tree: Sequence[OSWindow]) -> OSWindow | None:
    """The OS window kitty acts on: the focused one, else the last focused one."""
    return next((w for w in tree if w["is_focused"]), None) or next((w for w in tree if w["last_focused"]), None)
