"""Change tracker: turns kitty's watcher events into one snapshot pass per burst of changes. Pure, no I/O.

kitty calls the watchers on its main thread, as often as on every title
change, so an event only records what it reports and asks for a pass:

- a tab-bar change (`on_tab_bar_dirty`) asks for a pass; the pass then finds
  which Workspaces changed by comparing every tab's shape with the last pass's;
- a reported directory (`on_cwd_change`, shell integration) is stored for its
  window, which marks the window's Workspace changed;
- a command's start or stop (`on_cmd_startstop`) stores or clears the
  window's command line, which marks its Workspace too;
- a confirmed quit (`on_quit`) runs a pass at once and ends the tracking, so a
  deliberate quit loses nothing to the timer and the windows kitty then closes
  discard nothing;
- a focused window (`on_focus_change`) of a Workspace other than the one
  focused last bumps Workspace recency (kitty_workspaces_recency) and asks
  for a pass, which saves the recency in the snapshot index; another window
  of the same Workspace, or one of no Workspace, records nothing.

The first request of a burst arms one main-loop timer of BURST_S; later
requests ride on it. A pass also rebuilds a Workspace whose tabs moved to
another OS window group, since its snapshot records each tab's group. A
Workspace that was open at the last pass and is gone while kitty still has
tabs ended on purpose (`close_session`, its last tab closed, or the OS window
holding all its tabs closed while another stays) and is marked for discard.
When kitty has no tab left it is ending, and nothing is discarded; a quit,
a logout or a shutdown is a confirmed quit to kitty, so its OS windows
closing afterwards discard nothing either.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Final

from kitty_workspaces_recency import WorkspaceRecency
from kitty_workspaces_reports import WindowReportStore

from kitty_workspaces.kitty_read import KittyRead, TabRead, WindowReports

BURST_S: Final = 0.2
"""How long a burst of changes may last before its pass runs (Zed merges workspace saves over 200 ms)."""

ArmTimer = Callable[[float, Callable[[], None]], None]
"""Calls the callback once, on kitty's main loop, after the delay in seconds."""


@dataclass(frozen=True, slots=True)
class PassPlan:
    """What a pass writes, from one kitty read."""

    changed: tuple[str, ...]
    """The Workspaces whose snapshots are built again, in Workspace order."""
    discarded: frozenset[str]
    """The Workspaces that ended while kitty kept running: their snapshots are deleted."""
    shapes: Mapping[str, tuple[TabRead, ...]]
    """Every open Workspace's tabs, in Workspace order."""
    window_ids: frozenset[int]
    """Every window kitty has."""
    tab_groups: Mapping[str, tuple[int, ...]] = field(default_factory=dict[str, tuple[int, ...]])
    """Every open Workspace's OS window group of each tab, in tab order (KittyRead.tab_groups)."""


class ChangeTracker:
    def __init__(
        self,
        arm_timer: ArmTimer,
        run_pass: Callable[[], None],
        burst_s: float = BURST_S,
        recency: WorkspaceRecency | None = None,
        report_store: WindowReportStore | None = None,
    ) -> None:
        self._arm_timer = arm_timer
        self._run_pass = run_pass
        self._burst_s = burst_s
        self._armed = False
        self._ended = False
        self._marked_windows: set[int] = set()
        self._reports = WindowReportStore() if report_store is None else report_store
        """The shell-integration reports; the watcher hands in this kitty's own (kitty_workspaces_reports)."""
        self._last_shapes: dict[str, tuple[TabRead, ...]] = {}
        self._last_tab_groups: dict[str, tuple[int, ...]] = {}
        self.recency = WorkspaceRecency() if recency is None else recency
        """The Workspace recency the pass saves; the watcher hands in this kitty's own."""

    @property
    def reported_cwds(self) -> Mapping[int, str]:
        """The directory each window last reported through shell integration."""
        return self._reports.cwds

    @property
    def commands(self) -> Mapping[int, str]:
        """The command line each window's shell is running, as shell integration reported it."""
        return self._reports.commands

    @property
    def reports(self) -> WindowReports:
        """Both of the above, as a pass hands them to the tabs it captures."""
        return WindowReports(cwds=self._reports.cwds, commands=self._reports.commands)

    def tab_bar_changed(self) -> None:
        self._request_pass()

    def workspace_focused(self, name: str | None) -> None:
        """A window of the Workspace `name` (None: of no Workspace) has focus; a switch of Workspace asks for a pass."""
        if self.recency.activated(name):
            self._request_pass()

    def cwd_reported(self, window_id: int, cwd: str) -> None:
        if self._ended:
            return
        self._reports.cwd_reported(window_id, cwd)
        self._mark_window(window_id)

    def command_started(self, window_id: int, cmdline: str) -> None:
        if self._ended:
            return
        self._reports.command_started(window_id, cmdline)
        self._mark_window(window_id)

    def command_stopped(self, window_id: int) -> None:
        if self._ended:
            return
        self._reports.command_stopped(window_id)
        self._mark_window(window_id)

    def quit_confirmed(self) -> None:
        """Run one last pass now; no pass runs after it."""
        if self._ended:
            return
        self._ended = True
        self._run_pass()

    def plan(self, read: KittyRead) -> PassPlan:
        """What changed since the last settled pass, read off `read`."""
        shapes = read.workspaces()
        tab_groups = read.tab_groups()
        window_workspaces = read.window_workspaces()
        marked = {window_workspaces.get(window_id) for window_id in self._marked_windows}
        changed = tuple(
            name
            for name, tabs in shapes.items()
            if name in marked
            or self._last_shapes.get(name) != tabs
            or self._last_tab_groups.get(name) != tab_groups.get(name)
        )
        ended = frozenset(self._last_shapes.keys() - shapes.keys()) if read.has_tabs() else frozenset[str]()
        return PassPlan(
            changed=changed,
            discarded=ended,
            shapes=shapes,
            window_ids=frozenset(window_workspaces),
            tab_groups=tab_groups,
        )

    def settled(self, plan: PassPlan) -> None:
        """The pass of `plan` wrote everything: later passes compare with it. Forgets windows that are gone."""
        self._last_shapes = dict(plan.shapes)
        self._last_tab_groups = dict(plan.tab_groups)
        self._marked_windows.clear()
        self._reports.keep_only(plan.window_ids)

    def failed(self) -> None:
        """The pass failed part-way: the next pass builds every Workspace again."""
        self._last_shapes.clear()
        self._last_tab_groups.clear()

    def _mark_window(self, window_id: int) -> None:
        self._marked_windows.add(window_id)
        self._request_pass()

    def _request_pass(self) -> None:
        if self._armed or self._ended:
            return
        self._armed = True
        self._arm_timer(self._burst_s, self._timer_fired)

    def _timer_fired(self) -> None:
        self._armed = False
        if not self._ended:
            self._run_pass()
