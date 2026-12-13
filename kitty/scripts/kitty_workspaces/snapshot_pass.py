"""Snapshot pass: the Main kitty keeps a Workspace snapshot of every open Workspace and resumes them at start-up.

The refresh watcher starts this in every kitty; only the Main kitty
(main_kitty) keeps snapshots. Watcher events feed the change tracker, and once
per burst of changes a pass on kitty's main thread:

1. reads every tab's shape through the kitty object reader (kitty_objects),
   or through `ls` (ls_reader) once that reader reported kitty changed, and
   gives each Workspace tab's windows the tab's Lasting tab id where they
   lack it (lasting_tab_ids, through kitty's `set-user-vars`);
2. builds the snapshot of each changed Workspace (snapshot_writer), reading
   only those Workspaces' layouts and windows' directories and command lines,
   and starting again each window's Resumable program (resumable_programs,
   its rules loaded once per kitty);
3. builds the snapshot index: the OS window groups with their Workspaces in
   Workspace order and the Sidebar's group, the active Workspace, and
   Workspace recency (kitty_workspaces_recency); a pass that finds kitty with
   no tab left (kitty ending) keeps the last index;
4. writes each file whose text changed (snapshot_files), and deletes the
   snapshot of each Workspace that ended while kitty kept running.

Measured inside a private kitty 0.51.1 (2026-12-06; live test
test_live_snapshots.BudgetTest), Workspaces of 5 one-window tabs, one
Workspace's snapshot rebuilt and rewritten per pass, 60 passes, 7 runs: at
21 windows a median of 0.52-0.84 ms of kitty's main thread (90th percentile
0.61-1.1 ms), at 41 windows 0.66-0.90 ms (0.74-1.0 ms); a pass through `ls`
took 15.4-16.4 ms and 20.4-21.0 ms. Reading every tab's shape is most of it.
In most runs one early pass in a fresh kitty took 7 ms, once per process. The
live test holds the median and the 90th percentile under BUDGET_S.

On the main-loop tick after load, the Main kitty resumes the Workspaces of
the snapshot index (restore_planner): each opens from its snapshot through
`goto_session` in kitty's first OS window, each tab that was in a later OS
window moves to that OS window (kitty's `detach-tab`, which opens it for the
first tab), the Sidebar is docked in the OS window that held it, and the
active Workspace is switched to last. The index is read at load, so the
Sidebar auto-start (kitty_sidebar_autostart) knows to leave the Sidebar to
the restore (`restore_places_sidebar`). An index it cannot read is refused
and logged on kitty's stderr, and the auto-start docks the Sidebar as
without one; the next pass writes a fresh index. Without an index, start-up
is as before. The first pass after the restore loads Workspace recency from
the index, replacing what the restore's own switches recorded: kitty delivers
their focus changes only once its OS window shows (measured 42 ms after the
restore on a private kitty 0.51.1), well before that pass (BURST_S).
"""

from __future__ import annotations

import os
import sys
import traceback
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Protocol

from kitty_workspaces_recency import RecencyEntry, WorkspaceRecency
from kitty_workspaces_reports import WindowReportStore

from kitty_workspaces.adapter import LAUNCH_ARGS, KittyWorkspaces, kitty_argument
from kitty_workspaces.change_tracker import ArmTimer, ChangeTracker
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import KittyObjectReader, main_loop_timer, startup_facts
from kitty_workspaces.kitty_read import KittyRead, TabRead
from kitty_workspaces.lasting_tab_ids import LastingTabIds, indexed_ids
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.main_kitty import MainKittyLock, claim
from kitty_workspaces.restore_planner import DockSidebar, MoveTab, OpenSnapshot, SwitchTo, plan_restore
from kitty_workspaces.resumable_programs import NO_RESUMABLE_PROGRAMS, ResumableRules, load_rules
from kitty_workspaces.snapshot_files import SnapshotFiles, snapshot_file_name, snapshots_dir
from kitty_workspaces.snapshot_index import (
    SnapshotIndex,
    SnapshotIndexError,
    index_text,
    os_window_groups,
    parse_index,
)
from kitty_workspaces.snapshot_writer import LASTING_TAB_ID_VAR, snapshot_text, tab_os_windows
from kitty_workspaces.transports import BossTransport, RemoteControlBoss

BUDGET_S: Final = 0.002
"""The main-thread time a pass may take (median and 90th percentile), one 5-window Workspace changed, up to 41 windows."""
_PREFIX: Final = "kitty_workspaces.snapshot_pass:"


@dataclass
class _Startup:
    restore_places_sidebar: bool = False


_STARTUP: Final = _Startup()
"""What this kitty's start-up decided; kitty imports this module once per process, with the watchers."""


def restore_places_sidebar() -> bool:
    """Whether this kitty's start-up restore places the Sidebar, instead of the Sidebar auto-start.

    True in the Main kitty when it has a snapshot index it can read: the restore
    docks the Sidebar in the OS window that held it, or nowhere if none did.
    """
    return _STARTUP.restore_places_sidebar


class KittyReader(Protocol):
    def read(self) -> KittyRead: ...


class Restorer(Protocol):
    """What a restore asks of kitty."""

    def open_snapshot(self, path: Path) -> None:
        """Open the Workspace snapshot at `path`; kitty names the Workspace after the file stem."""
        ...

    def move_tab(self, tab_id: int, next_to_window: int | None) -> None:
        """Move tab `tab_id` to the OS window of the window `next_to_window`; to a new OS window when None."""
        ...

    def dock_sidebar(self, next_to_window: int) -> None:
        """Dock the Sidebar in the OS window of the window `next_to_window`."""
        ...

    def switch_to(self, name: str) -> None: ...


@dataclass(frozen=True, slots=True)
class KittyRestorer:
    transport: BossTransport

    def open_snapshot(self, path: Path) -> None:
        self.transport.action("goto_session", kitty_argument(str(path)))

    def move_tab(self, tab_id: int, next_to_window: int | None) -> None:
        target = () if next_to_window is None else (f"--target-tab=window_id:{next_to_window}",)
        self.transport.boss.call_remote_control(None, ("detach-tab", f"--match=id:{tab_id}", *target))

    def dock_sidebar(self, next_to_window: int) -> None:
        # The `launch` action docks an os-window-dock in the OS window of its --next-to window's tab.
        self.transport.action("launch", f"--next-to=id:{next_to_window}", *LAUNCH_ARGS)

    def switch_to(self, name: str) -> None:
        KittyWorkspaces(self.transport).switch_to(name)


@dataclass(frozen=True, slots=True)
class KittyLastingTabIdSetter:
    """Sets Lasting tab ids with kitty's remote-control `set-user-vars`, run in kitty's process."""

    boss: RemoteControlBoss

    def set_lasting_tab_id(self, window_ids: Sequence[int], lasting_tab_id: str) -> None:
        match = " or ".join(f"id:{window_id}" for window_id in window_ids)
        self.boss.call_remote_control(
            None, ("set-user-vars", f"--match={match}", f"{LASTING_TAB_ID_VAR}={lasting_tab_id}")
        )


class SnapshotKeeper:
    """The Main kitty's Workspace snapshots: its change tracker, its passes and its restore.

    With `lasting_tab_ids`, each pass first gives every Workspace tab its Lasting tab id; without, it assigns none.
    With `recency`, its change tracker keeps that Workspace recency, which each pass saves and the restore loads.
    With `reports`, its change tracker stores the windows' shell-integration reports there (kitty_workspaces_reports).
    `rules` say which windows' programs a snapshot starts again (resumable_programs); by default none, all shells.
    """

    def __init__(
        self,
        reader: KittyReader,
        fallback: Callable[[], KittyReader],
        files: SnapshotFiles,
        arm_timer: ArmTimer,
        lasting_tab_ids: LastingTabIds | None = None,
        recency: WorkspaceRecency | None = None,
        rules: ResumableRules = NO_RESUMABLE_PROGRAMS,
        reports: WindowReportStore | None = None,
    ) -> None:
        self.files = files
        self.tracker = ChangeTracker(arm_timer, self._pass_reporting, recency=recency, report_store=reports)
        self._reader = reader
        self._fallback = fallback
        self._lasting_tab_ids = lasting_tab_ids
        self._rules = rules
        self._restored_recency: Mapping[str, RecencyEntry] | None = None
        """The recency of the index restored; the next pass loads it."""

    def run_pass(self) -> None:
        """One pass; through `ls` from now on when the kitty object reader reports kitty changed."""
        try:
            self._pass()
        except KittyInternalsChanged:
            self._reader = self._fallback()
            self._pass()

    def read_index(self) -> SnapshotIndex | None:
        """The snapshot index; None when there is none, or when it is refused (logged on kitty's stderr)."""
        text = self.files.read_index()
        if text is None:
            return None
        try:
            return parse_index(text)
        except SnapshotIndexError as error:
            print(f"{_PREFIX} restore skipped, the snapshot index is refused: {error}", file=sys.stderr)
            return None

    def restore(self, kitty: Restorer, index: SnapshotIndex) -> None:
        """Resume the Workspaces of `index` (restore_planner), in kitty's OS window and the ones the restore opens."""
        restored: _RestoredOSWindows | None = None
        for step in plan_restore(index, self._snapshot_tabs):
            match step:
                case OpenSnapshot(name=name):
                    path = self.files.snapshot_path(name)
                    if path is not None:
                        kitty.open_snapshot(path)
                case MoveTab(workspace=name, tab=tab, os_window=group):
                    restored = restored or _RestoredOSWindows(self._read())
                    restored.move(kitty, name, tab, group)
                case DockSidebar(os_window=group):
                    restored = restored or _RestoredOSWindows(self._read())
                    restored.dock_sidebar(kitty, group)
                case SwitchTo(name=name):
                    kitty.switch_to(name)
        self._restored_recency = index.recency

    def _snapshot_tabs(self, name: str) -> tuple[int, ...] | None:
        text = self.files.read_snapshot(name)
        return None if text is None else tab_os_windows(text)

    def _read(self) -> KittyRead:
        try:
            return self._reader.read()
        except KittyInternalsChanged:
            self._reader = self._fallback()
            return self._reader.read()

    def _pass(self) -> None:
        read = self._reader.read()
        if self._restored_recency is not None:
            self.tracker.recency.load(self._restored_recency)
            self._restored_recency = None
        if self._lasting_tab_ids is not None:
            read = self._lasting_tab_ids.assign(read)
        plan = self.tracker.plan(read)
        try:
            for name in plan.changed:
                captures = [
                    replace(tab.capture(self.tracker.reports), lasting_tab_id=tab.lasting_tab_id, os_window=group)
                    for tab, group in zip(plan.shapes[name], plan.tab_groups[name], strict=True)
                ]
                self.files.write_snapshot(name, snapshot_text(captures, self._rules))
            for name in plan.discarded:
                self.files.remove_snapshot(name)
            if read.has_tabs():
                # With no tab left kitty is ending: the index keeps the OS windows it had.
                kept = tuple(name for name in plan.shapes if snapshot_file_name(name) is not None)
                active = read.active_workspace()
                index = SnapshotIndex(
                    os_windows=os_window_groups(read, kept),
                    active=active if active in kept else None,
                    lasting_tab_ids=indexed_ids(plan.shapes, kept),
                    recency=self.tracker.recency.entries(),
                )
                self.files.write_index(index_text(index))
        except Exception:
            self.tracker.failed()
            raise
        self.tracker.settled(plan)

    def _pass_reporting(self) -> None:
        # Runs from kitty's main-loop timer and its quit watcher, neither of which may see an exception.
        try:
            self.run_pass()
        except Exception:
            traceback.print_exc()


class _RestoredOSWindows:
    """kitty's OS windows during a restore: where each opened Workspace's tabs are, and a window in each group's OS window.

    Read once all Workspaces are open, all in the OS window kitty acts on (the first group's).
    """

    def __init__(self, read: KittyRead) -> None:
        home = read.active_os_window if 0 <= read.active_os_window < len(read.os_windows) else 0
        tabs = read.os_windows[home] if read.os_windows else ()
        self._tabs: dict[str, list[TabRead]] = {}
        for tab in tabs:
            if tab.workspace is not None:
                self._tabs.setdefault(tab.workspace, []).append(tab)
        self._anchors: dict[int, int] = {}
        """A window in each group's OS window, by group."""
        first = next((window for tab in tabs if (window := _first_window(tab)) is not None), None)
        if first is not None:
            self._anchors[0] = first

    def move(self, kitty: Restorer, name: str, tab_index: int, group: int) -> None:
        tabs = self._tabs.get(name, [])
        if not 0 <= tab_index < len(tabs) or (window := _first_window(tabs[tab_index])) is None:
            return
        kitty.move_tab(tabs[tab_index].tab_id, self._anchors.get(group))
        self._anchors.setdefault(group, window)

    def dock_sidebar(self, kitty: Restorer, group: int) -> None:
        window = self._anchors.get(group, self._anchors.get(0))
        if window is not None:
            kitty.dock_sidebar(window)


def _first_window(tab: TabRead) -> int | None:
    return next((window for group in tab.groups for window in group), None)


@dataclass(frozen=True, slots=True)
class MainKitty:
    """This kitty as the Main kitty: its lock, held as long as this object lives, and its snapshots."""

    lock: MainKittyLock
    keeper: SnapshotKeeper


def start(
    boss: RemoteControlBoss,
    environ: Mapping[str, str] = os.environ,
    recency: WorkspaceRecency | None = None,
    reports: WindowReportStore | None = None,
) -> MainKitty | None:
    """Make this kitty the Main kitty if it may be and no other is, and resume its Workspaces on the next tick.

    Its passes save `recency` and read the shell-integration reports its tracker stores in `reports`.
    None when this kitty is not the Main kitty.
    """
    lock = claim(startup_facts(boss), environ)
    if lock is None:
        return None
    transport = BossTransport(boss)
    arm_timer = main_loop_timer()
    keeper = SnapshotKeeper(
        KittyObjectReader(boss),
        lambda: LsReader(transport),
        SnapshotFiles(snapshots_dir(environ)),
        arm_timer,
        LastingTabIds(KittyLastingTabIdSetter(boss)),
        recency,
        # Loaded once per kitty; a missing or unreadable rules file logs once and leaves every window a shell.
        rules=load_rules(),
        reports=reports,
    )

    index = keeper.read_index()
    _STARTUP.restore_places_sidebar = index is not None
    if index is not None:

        def restore() -> None:
            try:
                keeper.restore(KittyRestorer(transport), index)
            except Exception:
                traceback.print_exc()

        # kitty loads watchers before it has an OS window: goto_session needs the first one.
        arm_timer(0, restore)
    return MainKitty(lock, keeper)
