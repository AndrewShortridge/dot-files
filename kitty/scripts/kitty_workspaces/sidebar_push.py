"""Sidebar push: the row step, which sends this kitty's Sidebar its Workspace rows once per burst of changes.

Every kitty with the Workspace watcher runs it, the Main kitty included,
on a burst timer of its own: kitty's tab-bar changes arm it, and once
ROW_QUIET_S passes without a change (or ROW_MAX_WAIT_S after the first, so
a steady stream of changes cannot hold it back) the row step reads the tabs
of the OS window the Sidebar is docked in, and only those (through the
kitty object reader, or its `ls` fallback). It makes their Workspace rows
(name, index, active flag, tab count, whether it is Ad-hoc, the Repo status
of its Workspace repo, and its agent mark) and pushes them as one row
message (row_codec) on the kitty's nudge channel, unless it is the message
it sent last. The Sidebar then redraws without asking kitty. The "did not
fit" message is the one always sent again: it is the same bytes whatever
the rows, and the Sidebar reads kitty itself on each one. Without a Sidebar
it reads one attribute per OS window and sends nothing.

Whether a Workspace is Ad-hoc comes from this kitty's recipe names
(kitty_workspaces_recipes), which list the recipes directory only at load,
when a recipe is saved, and when a row meets a Workspace name the row step
before did not have; saving a recipe also runs a row step at once
(`RowPasses.recipe_saved`). That one keeps each row's Workspace repo from
the row step before, reading no window: only the Ad-hoc marker can change
with a save, and any other change has armed a burst of its own.

Each Workspace's Repo status comes from the Workspace repos
(workspace_repos), which hold this kitty's Repo status store while it shows
a Sidebar, and nothing otherwise. kitty's events touch the Workspace repo of
the window concerned (`RowPasses.window_touched`): a directory reported or
focus moving always runs a row step, since either may move a Workspace to
another repository; a finished command runs one only when the rows may
show otherwise: a Repo status changed, or the window's directory or the
window itself (a row's active window) now resolves to another repository
or none (`WorkspaceRepos.touch`). A file nvim saved, or a git command
fugitive ran, names a directory (the nvim save hook's user var,
`directory_touched`): the shown Workspace repo it is in is touched, and the
row step runs only when a Repo status changed. A Sidebar that starts
listening says so (`sidebar_listening`), so the rows are pushed again even
when they repeat the last message: the one sent while it was starting
found nobody listening.

Each touch, and each Workspace repo a row step finds new, schedules a dirty
check (repo_status_store). The row step's tick timer, a one-shot main-loop
timer of its own, runs the store's `tick` only while a check is due or
running, as soon as `next_tick_s` says, and is armed again after each tick,
row step and touch that leaves work; a tick that changed a Repo status arms
the burst like any other change. With no check due or running, no tick
timer is armed: a repository resting after a timed-out check (the back-off,
`BACKOFF_S` in repo_status_store) arms none until a touch after the rest.

Each Workspace's agent mark is the fold (agent_state) of the Agent table's
records (kitty_workspaces_agents.PROCESS_AGENTS) for the windows of its tabs,
docks included but the OS window's own, made where the Sidebar's own read of
kitty makes it (domain.workspace_rows). kitty marks the tab bar dirty right
after it tells the watcher of any change of a window's records, which arms
the burst like any other change; with an empty table no window is read. A
report that changes no state, such as a new progress, makes the same message,
which is not sent again.

The burst timer is the one the Sidebar's own debouncer had when it read kitty
itself, so a change shows as fast as then; the snapshot pass keeps its
slower timer (change_tracker) and pushes nothing.
"""

from __future__ import annotations

import os
import time
import traceback
from collections.abc import Callable, Iterator, Mapping, Sequence
from types import MappingProxyType
from typing import Final, Protocol

from kitty_workspaces_agents import PROCESS_AGENTS, AgentRecord
from kitty_workspaces_recipes import PROCESS_RECIPES, RecipeNames
from kitty_workspaces_reports import PROCESS_REPORTS

from kitty_workspaces.agent_state import AgentEntry, window_entry
from kitty_workspaces.change_tracker import ArmTimer
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.domain import OSWindowSnapshot, TabSnapshot, WorkspaceRow, ad_hoc_marked, workspace_rows
from kitty_workspaces.git_status_check import GitStatusSpawner, git_on_path
from kitty_workspaces.kitty_objects import KittyObjectReader, exit_watch, main_loop_timer, window_place
from kitty_workspaces.kitty_read import TabRead
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.nudge import send_rows
from kitty_workspaces.recipe_files import kitty_recipes_dir, recipe_names
from kitty_workspaces.repo_files import OsRepoFiles
from kitty_workspaces.row_codec import ROWS_DID_NOT_FIT, encode_rows
from kitty_workspaces.transports import BossTransport, RemoteControlBoss
from kitty_workspaces.workspace_repos import WorkspaceRepos

ROW_QUIET_S: Final = 0.03
"""A burst of tab-bar changes is over once this long passes without one."""
ROW_MAX_WAIT_S: Final = 0.1
"""At the latest, the rows are pushed this long after a burst's first change."""


_NOTHING_HELD: Final[Mapping[int, AgentRecord]] = MappingProxyType({})


def os_window_rows(
    tabs: Sequence[TabRead], held: Mapping[int, AgentRecord] = _NOTHING_HELD
) -> tuple[WorkspaceRow, ...]:
    """The Workspace rows of an OS window with `tabs`, each with the agent mark of its windows' `held` records, as the
    Sidebar's own read of kitty makes them.

    No window is read when nothing is held.
    """
    active = next((tab.workspace for tab in tabs if tab.is_active), None)
    snapshot = OSWindowSnapshot(
        tabs=tuple(TabSnapshot(tab.workspace) for tab in tabs),
        active_workspace=active,
        agents=tuple(_held_entries(tabs, held)) if held else (),
    )
    return workspace_rows(snapshot)


def _held_entries(tabs: Sequence[TabRead], held: Mapping[int, AgentRecord]) -> Iterator[AgentEntry]:
    """The Agent entry of each window of `tabs` in a Workspace holding a record of `held`."""
    for tab in tabs:
        if tab.workspace is None:
            continue
        for window_id in tab.tab_windows():
            if (record := held.get(window_id)) is not None:
                yield window_entry(window_id, record, tab.tab_id, tab.workspace)


class AgentReads(Protocol):
    @property
    def held(self) -> Mapping[int, AgentRecord]:
        """The most urgent record of each window holding one (kitty_workspaces_agents.AgentTable)."""
        ...


class SidebarRows:
    """The row step of kitty `kitty_pid`: pushes its Sidebar the rows of the Sidebar's OS window."""

    def __init__(
        self, uid: int, kitty_pid: int, recipes: RecipeNames, repos: WorkspaceRepos, agents: AgentReads
    ) -> None:
        self.uid = uid
        self.kitty_pid = kitty_pid
        self.recipes = recipes
        """Which Workspaces have a recipe; the rest are marked Ad-hoc."""
        self.repos = repos
        """Each Workspace's Repo status, while kitty shows a Sidebar."""
        self.agents = agents
        """Each window's Agent state, folded into its Workspace's agent mark."""
        self._sent: bytes | None = None
        """The message pushed last; None when the next push goes out whatever it says, and after a "did not fit" message."""

    def push(self, sidebar_tabs: Sequence[TabRead] | None, now: float, *, same_repos: bool = False) -> None:
        """Push the rows of an OS window with `sidebar_tabs` at the time `now`; nothing when kitty has no Sidebar (None)
        or they did not change.

        With `same_repos`, each row keeps the Workspace repo it had at the
        last row step (`WorkspaceRepos.last_shown`). Never raises into the
        pass: a failed send is printed on kitty's stderr.
        """
        if sidebar_tabs is None:
            self.repos.hidden(now)
            self._sent = None
            return
        try:
            rows = os_window_rows(sidebar_tabs, self.agents.held)
            rows = ad_hoc_marked(rows, self.recipes.recipe_names(frozenset(row.name for row in rows)))
            repos = self.repos
            message = encode_rows(
                repos.last_shown(rows) if same_repos and repos.showing else repos.shown(rows, sidebar_tabs, now)
            )
            if message != self._sent:
                send_rows(self.uid, self.kitty_pid, message)
                self._sent = None if message == ROWS_DID_NOT_FIT else message
        except OSError:
            traceback.print_exc()

    def sidebar_listening(self) -> None:
        """A Sidebar started listening: the next push goes out even when it repeats the last one."""
        self._sent = None


class SidebarReader(Protocol):
    def sidebar_tabs(self) -> tuple[TabRead, ...] | None:
        """The tabs of the Sidebar's OS window; None when kitty has no Sidebar."""
        ...


class RowBurst:
    """Merges a burst of changes into one call of `fire`: `quiet_s` after the last change, `max_wait_s` after the first.

    kitty's main-loop timers are one-shot, so the first change arms one, and
    a timer that fires before the burst is over arms the next for the rest.
    """

    def __init__(
        self,
        arm_timer: ArmTimer,
        fire: Callable[[], None],
        clock: Callable[[], float],
        quiet_s: float = ROW_QUIET_S,
        max_wait_s: float = ROW_MAX_WAIT_S,
    ) -> None:
        self._arm_timer = arm_timer
        self._fire = fire
        self._clock = clock
        self._quiet_s = quiet_s
        self._max_wait_s = max_wait_s
        self._pending = False
        self._last = 0.0

    def changed(self) -> None:
        now = self._clock()
        self._last = now
        if not self._pending:
            self._pending = True
            self._arm_timer(self._quiet_s, lambda: self._timer_fired(now))

    def _timer_fired(self, first: float) -> None:
        due = min(self._last + self._quiet_s, first + self._max_wait_s)
        now = self._clock()
        if now < due:
            self._arm_timer(due - now, lambda: self._timer_fired(first))
            return
        self._pending = False
        self._fire()


class RowPasses:
    """The row step of this kitty, once per burst of changes (`burst.changed()`)."""

    def __init__(
        self,
        reader: SidebarReader,
        fallback: Callable[[], SidebarReader],
        rows: SidebarRows,
        arm_timer: ArmTimer,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.burst = RowBurst(arm_timer, self.run_pass_reported, clock)
        self._reader = reader
        self._fallback = fallback
        self._rows = rows
        self._arm_timer = arm_timer
        self._clock = clock
        self._reads_windows = True
        """False once kitty_objects reported that kitty's internals moved: events then re-read every shown repo."""
        self._tick_armed = False
        """The tick timer is armed: it fires once, then arms itself again while the store has work."""

    def run_pass(self, *, same_repos: bool = False) -> None:
        """One row step; through `ls` from now on when the kitty object reader reports kitty changed.

        With `same_repos`, the rows keep the Workspace repos of the last row step (`SidebarRows.push`).
        """
        now = self._clock()
        try:
            self._rows.push(self._reader.sidebar_tabs(), now, same_repos=same_repos)
        except KittyInternalsChanged:
            self._reader = self._fallback()
            self._rows.push(self._reader.sidebar_tabs(), now, same_repos=same_repos)
        self._ensure_ticking()

    def window_touched(self, window: object, *, always_push: bool) -> None:
        """kitty's event on the kitty Window `window`: touch its Workspace repo, then push if `always_push` or it changed.

        Nothing while kitty shows no Sidebar: `window` is not even read.
        """
        repos = self._rows.repos
        if not repos.showing:
            return
        now = self._clock()
        if self._reads_windows:
            try:
                changed = repos.touch(window_place(window), now)
            except KittyInternalsChanged:
                self._reads_windows = False
                changed = repos.touch_shown(now)
        else:
            changed = repos.touch_shown(now)
        if always_push or changed:
            self.burst.changed()
        self._ensure_ticking()

    def directory_touched(self, directory: str) -> None:
        """The nvim save hook named `directory`: touch the shown Workspace repo it is in, then push if it changed.

        Nothing while kitty shows no Sidebar. No kitty Window is read, so it holds when kitty's internals moved.
        """
        repos = self._rows.repos
        if not repos.showing:
            return
        if repos.touch_directory(directory, self._clock()):
            self.burst.changed()
        self._ensure_ticking()

    def sidebar_listening(self) -> None:
        """A Sidebar started listening for pushes: push it the rows, even when they repeat the last push."""
        self._rows.sidebar_listening()
        self.burst.changed()

    def run_pass_reported(self) -> None:
        """One row step, any failure printed on kitty's stderr: kitty's main-loop timers may not see an exception."""
        self._run_reported(same_repos=False)

    def recipe_saved(self) -> None:
        """A recipe was saved: one row step at once, keeping the last row step's Workspace repos; failures printed."""
        self._run_reported(same_repos=True)

    def _run_reported(self, *, same_repos: bool) -> None:
        try:
            self.run_pass(same_repos=same_repos)
        except Exception:
            traceback.print_exc()

    def _ensure_ticking(self) -> None:
        """Arm the tick timer when the store has work and it is not armed yet."""
        if self._tick_armed:
            return
        delay_s = self._rows.repos.next_tick_s()
        if delay_s is not None:
            self._tick_armed = True
            self._arm_timer(delay_s, self._tick_reported)

    def _tick_reported(self) -> None:
        """The tick timer fired: collect and start dirty checks, arm the burst on a change, then the next tick.

        A failure is printed on kitty's stderr and arms no next tick; the next touch or row step does.
        """
        self._tick_armed = False
        try:
            if self._rows.repos.tick(self._clock()):
                self.burst.changed()
            self._ensure_ticking()
        except Exception:
            traceback.print_exc()


def this_kittys_rows(boss: object) -> SidebarRows:
    """The rows of the kitty `boss`, the one this runs in: its process's recipe names, window reports and Agent table,
    read from its own system, dirty checked with the git on its PATH."""
    repos = WorkspaceRepos(PROCESS_REPORTS, OsRepoFiles(), _dirty_checks(boss))
    return SidebarRows(os.getuid(), os.getpid(), PROCESS_RECIPES, repos, PROCESS_AGENTS)


def _dirty_checks(boss: object) -> GitStatusSpawner | None:
    """The dirty checks of the kitty `boss`; None, said on its stderr, when kitty's exit notifications moved."""
    try:
        return git_on_path(exit_watch(boss))
    except KittyInternalsChanged:
        return None


def start_rows(boss: RemoteControlBoss, rows: SidebarRows) -> RowPasses:
    """The row passes of this kitty; its recipe names are listed now, then as kitty_workspaces_recipes says."""
    transport = BossTransport(boss)
    passes = RowPasses(KittyObjectReader(boss), lambda: LsReader(transport), rows, main_loop_timer())
    recipes_dir = kitty_recipes_dir()
    rows.recipes.start(lambda: recipe_names(recipes_dir), passes.recipe_saved)
    return passes
