"""Workspace model: the open Workspaces of one OS window in Workspace order, and the names new Workspaces may take. Pure, no I/O.

Navigation and the Sidebar consume these rows and nothing else; none of them
re-derives Workspace order or the active Workspace. Each row's agent mark is
the fold (agent_state) of the Agent entries of its Workspace's windows, made
here alike for the row step's rows (from the Agent table) and the Sidebar's
own read of kitty (from `ls`).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Container, Iterable
from dataclasses import dataclass, replace
from typing import Final

from kitty_workspaces.agent_state import AgentEntry, AgentMark, fold
from kitty_workspaces.repo_status import RepoStatus

_NEW_NAME: Final = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,63}")


@dataclass(frozen=True, slots=True)
class TabSnapshot:
    workspace: str | None
    """Name of the Workspace the tab belongs to; None when it belongs to none."""


@dataclass(frozen=True, slots=True)
class OSWindowSnapshot:
    tabs: tuple[TabSnapshot, ...]
    """Every tab of the OS window in tab-bar order, unfiltered."""
    active_workspace: str | None
    """Workspace of the active tab; None when it belongs to none."""
    sidebar_window_id: int | None = None
    """The Sidebar's window when the Sidebar is docked in this OS window."""
    sidebar_focused: bool = False
    """The Sidebar has keyboard focus: it is the active window of the focused OS window."""
    agents: tuple[AgentEntry, ...] = ()
    """The Agent entry of each window holding a record in its tabs of a Workspace: windows docked to a tab included,
    those docked to the OS window not."""


@dataclass(frozen=True, slots=True)
class OpenWorkspaces:
    """The Workspaces open in any OS window of one kitty, read at one moment."""

    names: frozenset[str]
    active: str | None
    """The Workspace of the active tab of the OS window kitty acts on; None when it belongs to none."""


@dataclass(frozen=True, slots=True)
class WorkspaceRow:
    name: str
    index: int
    """1-based position in Workspace order."""
    is_active: bool
    tab_count: int
    is_ad_hoc: bool = False
    """The Workspace has no Workspace recipe; False also when that is not known."""
    repo: RepoStatus | None = None
    """The Repo status of its Workspace repo; None when it has none, or when it is not known."""
    agent: AgentMark | None = None
    """The most urgent Agent state among its windows and how many are in it; None for none, or only `idle` ones."""


def workspace_rows(snapshot: OSWindowSnapshot) -> tuple[WorkspaceRow, ...]:
    """The open Workspaces in Workspace order (the order of each Workspace's first tab), each with its agent mark."""
    tab_counts = Counter(tab.workspace for tab in snapshot.tabs if tab.workspace is not None)
    agents: defaultdict[str | None, list[AgentEntry]] = defaultdict(list)
    for entry in snapshot.agents:
        agents[entry.workspace].append(entry)
    return tuple(
        WorkspaceRow(
            name=name,
            index=index,
            is_active=name == snapshot.active_workspace,
            tab_count=count,
            agent=fold(agents.get(name, ())),
        )
        for index, (name, count) in enumerate(tab_counts.items(), start=1)
    )


def ad_hoc_marked(rows: Iterable[WorkspaceRow], recipe_names: Container[str] | None) -> tuple[WorkspaceRow, ...]:
    """`rows` with each Workspace that has no name in `recipe_names` marked Ad-hoc; none marked when that is unknown."""
    if recipe_names is None:
        return tuple(rows)
    return tuple(replace(row, is_ad_hoc=row.name not in recipe_names) for row in rows)


def active_row(rows: Iterable[WorkspaceRow]) -> WorkspaceRow | None:
    """The active Workspace's row; None when the active tab belongs to no Workspace."""
    return next((row for row in rows if row.is_active), None)


def new_name_problem(name: str) -> str | None:
    """Why `name` cannot name a new Workspace; None when it can.

    1-64 of A-Z a-z 0-9 . _ -, so the name is safe as a recipe file stem and in
    kitty's command lines. It never starts with `.` or `-`: a recipe named
    `.x` would be a hidden file, and `--add-to-session=.` means the source
    window's session rather than a session named `.`.
    """
    if _NEW_NAME.fullmatch(name) is None:
        return f"{name!r} is not a Workspace name: use 1-64 of A-Z a-z 0-9 . _ -, starting with a letter, digit or _"
    return None
