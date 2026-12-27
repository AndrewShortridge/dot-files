"""The Sidebar's own read of kitty: its rows show the agent mark a push shows, folded from `ls`'s program status.

kitty 0.51.1 lists each window's program status records in `ls` (`Window.as_dict`), the same list it tells the
watcher, whose Agent table feeds the row step. The listings here are built as kitty sends them (fake_tree, and the
in-process `ls` of snapshot_fakes), each record kitty's `Record.as_dict` (program_status_probe, the shape
test_live_program_status pins against a real kitty).
"""

from __future__ import annotations

import io
import os
import random
import unittest
from collections.abc import Mapping, Sequence
from contextlib import redirect_stderr
from dataclasses import dataclass, replace
from typing import Final

from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow, Window
from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.fakes import sidebar_window, unused_kitty_pid
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.nudge import RowReceiver
from kitty_workspaces.row_codec import MAX_AGENT_COUNT, MAX_ROWS, ROWS_DID_NOT_FIT, VERSION, decode_rows, encode_rows
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_push import SidebarRows
from kitty_workspaces.sidebar_view import SidebarView, render
from kitty_workspaces.snapshot_fakes import (
    FakeGroup,
    FakeKittyBoss,
    FakeKittyWindow,
    dock_sidebar,
    kitty_boss,
    kitty_tab,
    no_repos,
)
from kitty_workspaces.transports import BossTransport, Transport
from kitty_workspaces_agents import AgentState, AgentTable
from kitty_workspaces_recipes import RecipeNames
from program_status_probe import program_status_record as record
from test_sidebar_app import HEIGHT, WIDTH, PipeScreen, SidebarLoopCase
from test_sidebar_push import MARK_CASES

UID: Final = os.getuid()
SIDEBAR_ID: Final = 99
BLOCKED_1: Final = AgentMark(AgentState.BLOCKED, 1)
STATES: Final = ("idle", "working", "done", "error", "blocked")


def no_recipes() -> frozenset[str]:
    """The recipes directory cannot be listed: no row is Ad-hoc, as in a push from a kitty that never listed it."""
    raise OSError("no recipes directory")


@dataclass
class ListingsInTurn:
    """A kitty answering each `ls` with the next of `listings`, the last one from then on; counts the reads."""

    listings: tuple[list[OSWindow], ...]
    reads: int = 0

    def ls(self) -> list[OSWindow]:
        listing = self.listings[min(self.reads, len(self.listings) - 1)]
        self.reads += 1
        return listing

    def action(self, name: str, *args: str) -> None:
        raise AssertionError(f"the Sidebar ran {name} {args}: these tests only read")

    def close_window(self, window_id: int) -> None:
        raise AssertionError(f"the Sidebar closed window {window_id}: these tests only read")


def sidebar_over(transport: Transport) -> Sidebar:
    """The Sidebar dock SIDEBAR_ID over the kitty `transport` reaches, not yet started."""
    return Sidebar(KittyWorkspaces(transport), SIDEBAR_ID, transient_errors=(), recipe_names=no_recipes)


def own_read(transport: Transport) -> Sidebar:
    """The Sidebar dock SIDEBAR_ID once it read kitty at start."""
    sidebar = sidebar_over(transport)
    sidebar.start()
    return sidebar


def listing(records: Mapping[int, Sequence[Mapping[str, object]]] | None) -> list[OSWindow]:
    """kitty's `ls`: OS window 1 shows the Sidebar beside alpha (windows 1, 2), beta (3, 4), gamma (5), delta (6),
    epsilon (7), zeta (8, window 9 docked to its tab), a tab of no Workspace (10) and alpha again (11); OS window 2
    holds eta (12). Each window lists `records[its id]`, [] when not there, and none lists a program status at all
    when `records` is None."""

    def listed(window_id: int) -> list[Mapping[str, object]] | None:
        return None if records is None else list(records.get(window_id, ()))

    def win(window_id: int, session: str, *, active: bool = False) -> Window:
        return window(window_id, session, active=active, program_status=listed(window_id))

    first = os_window(
        1,
        tab(
            1,
            win(1, "alpha", active=True),
            win(2, "alpha"),
            active=True,
            docks=(sidebar_window(SIDEBAR_ID, program_status=listed(SIDEBAR_ID)),),
        ),
        tab(2, win(3, "beta", active=True), win(4, "beta")),
        tab(3, win(5, "gamma", active=True)),
        tab(4, win(6, "delta", active=True)),
        tab(5, win(7, "epsilon", active=True)),
        tab(6, win(8, "zeta", active=True), tab_docks=(win(9, ""),)),
        tab(7, win(10, "", active=True)),
        tab(8, win(11, "alpha", active=True)),
        focused=True,
    )
    return [first, os_window(2, tab(9, win(12, "eta", active=True), active=True))]


PLAIN: Final = (
    WorkspaceRow("alpha", 1, True, 2),
    WorkspaceRow("beta", 2, False, 1),
    WorkspaceRow("gamma", 3, False, 1),
    WorkspaceRow("delta", 4, False, 1),
    WorkspaceRow("epsilon", 5, False, 1),
    WorkspaceRow("zeta", 6, False, 1),
)
"""The rows of `listing`'s OS window 1, with no agent mark."""


def marked(*marks: AgentMark | None) -> tuple[WorkspaceRow, ...]:
    """PLAIN with these agent marks, in Workspace order."""
    return tuple(replace(row, agent=mark) for row, mark in zip(PLAIN, marks, strict=True))


def view_of(rows: Sequence[WorkspaceRow]) -> SidebarView:
    return render(rows, WIDTH, HEIGHT, None)


class RecordedListingTest(unittest.TestCase):
    def test_records_in_every_state_show_each_workspaces_most_urgent_state_and_its_count(self) -> None:
        records = {
            1: [record("working", app="omp"), record("blocked", sub_id="bash", kind="permission", msg="Allow rm?")],
            2: [record("done", app="omp", msg="Finished")],
            3: [record("done", app="omp")],
            4: [record("done", app="omp", title="tests"), record("working", sub_id="tool")],
            5: [record("working", app="omp", progress=40), record("idle", sub_id="tool")],
            6: [record("idle", app="omp")],
            7: [record("working", app="omp"), record("error", sub_id="build", msg="exit 2")],
            9: [record("error", app="make")],
            10: [record("blocked", app="omp")],
            11: [record("blocked", app="terraform", kind="question")],
            12: [record("blocked", app="omp")],
            SIDEBAR_ID: [record("blocked", app="omp")],
        }
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            sidebar = own_read(ListingsInTurn((listing(records),)))
        expected = marked(
            AgentMark(AgentState.BLOCKED, 2),  # a sub-record counts, and so does alpha's other tab
            AgentMark(AgentState.DONE, 2),
            AgentMark(AgentState.WORKING, 1),
            None,  # only idle
            AgentMark(AgentState.ERROR, 1),
            AgentMark(AgentState.ERROR, 1),  # a window docked to the tab counts
        )  # a tab of no Workspace, the Sidebar's own dock and another OS window count nowhere
        self.assertEqual(sidebar.view(WIDTH, HEIGHT), view_of(expected))
        self.assertFalse(sidebar.failed)
        self.assertEqual(stderr.getvalue(), "")

    def test_a_listing_with_no_program_status_on_any_window_gives_rows_with_no_mark_and_no_error(self) -> None:
        listings = {"no program status listed": listing(None), "none held by any window": listing({})}
        for name, listed in listings.items():
            with self.subTest(name):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    sidebar = own_read(ListingsInTurn((listed,)))
                self.assertEqual(sidebar.view(WIDTH, HEIGHT), view_of(PLAIN))
                self.assertFalse(sidebar.failed)
                self.assertEqual(stderr.getvalue(), "")

    def test_a_record_the_sidebar_cannot_read_is_left_out_unsaid(self) -> None:
        records: dict[int, list[Mapping[str, object]]] = {
            3: [record("done", app="omp")],
            4: [record("done", app="omp"), record("sleeping", app="omp"), {**record("error"), "msg": None}],
            5: [record("sleeping", app="omp")],
        }
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            sidebar = own_read(ListingsInTurn((listing(records),)))
        done_2 = AgentMark(AgentState.DONE, 2)  # the unreadable `error` record would have shown `error`
        self.assertEqual(sidebar.view(WIDTH, HEIGHT), view_of(marked(None, done_2, None, None, None, None)))
        self.assertFalse(sidebar.failed)
        self.assertEqual(stderr.getvalue(), "", "the watcher's Agent table says it, on kitty's stderr")


def sidebar_kitty() -> FakeKittyBoss:
    """kitty acting on OS window 1, the Sidebar docked in it: alpha (windows 1, 2), beta (3, window 9 docked to its
    tab), a tab of no Workspace (4), alpha (5); OS window 2 holds gamma (6)."""
    first = [kitty_tab(1, "alpha", 1, 2), kitty_tab(2, "beta", 3), kitty_tab(3, "", 4), kitty_tab(4, "alpha", 5)]
    boss = kitty_boss(first, [kitty_tab(5, "gamma", 6)])
    manager = boss.os_window_map[1]
    manager.tabs[1].windows.tab_docks.append(FakeGroup(9, [FakeKittyWindow(9, "beta")]))
    dock_sidebar(manager, SIDEBAR_ID)
    return boss


WINDOWS: Final = (1, 2, 3, 4, 5, 6, 9, SIDEBAR_ID)
"""Every window of sidebar_kitty."""


def kitty_windows(boss: FakeKittyBoss) -> dict[int, FakeKittyWindow]:
    """Every window of `boss` by id, docks included."""
    found: dict[int, FakeKittyWindow] = {}
    for manager in boss.os_window_map.values():
        groups = [*manager.os_window_docks]
        for kitty_tab_ in manager.tabs:
            groups += [*kitty_tab_.windows.groups, *kitty_tab_.windows.tab_docks]
        found.update((window_.id, window_) for group in groups for window_ in group.windows)
    return found


class SameMarkAsPushTest(unittest.TestCase):
    """One kitty holding the same records gives the same Sidebar whether kitty pushed the rows or the Sidebar read them.

    The row step reads kitty's objects and folds the Agent table it was told the records into; the Sidebar reads
    `ls` (kitty's own, in process), which lists them.
    """

    def setUp(self) -> None:
        self.kitty_pid = unused_kitty_pid()
        self.receiver = RowReceiver(UID, self.kitty_pid)
        self.addCleanup(self.receiver.close)

    def both(self, boss: FakeKittyBoss, records: Mapping[int, Sequence[Mapping[str, object]]]) -> list[SidebarView]:
        """The Sidebar after a push and after its own read, once each window of `boss` holds `records[its id]`."""
        table = AgentTable()
        windows = kitty_windows(boss)
        for window_id, listed in records.items():
            windows[window_id].program_status = listed
            table.reported(window_id, list(listed), 0.0)
        rows = SidebarRows(UID, self.kitty_pid, RecipeNames(), no_repos(), table)  # never listed: no Ad-hoc
        rows.push(KittyObjectReader(boss).sidebar_tabs(), 0.0)
        message = self.receiver.drain()
        self.assertIsNotNone(message, "nothing was pushed")
        pushed = decode_rows(message or b"")
        return [view_of(pushed), own_read(BossTransport(boss)).view(WIDTH, HEIGHT)]

    def test_each_mix_of_states_shows_the_same_mark_on_both_paths(self) -> None:
        alpha = WorkspaceRow("alpha", 1, True, 2)
        beta = WorkspaceRow("beta", 2, False, 1)
        for name, (first, second, mark) in MARK_CASES.items():
            with self.subTest(name):
                pushed, read = self.both(sidebar_kitty(), {1: [record(first)], 5: [record(second)]})
                self.assertEqual(read, pushed)
                self.assertEqual(read, view_of((replace(alpha, agent=mark), beta)))

    def test_any_records_on_any_windows_show_the_same_marks_on_both_paths(self) -> None:
        for seed in range(40):
            rng = random.Random(seed)
            records = {
                window_id: [
                    record(rng.choice(STATES), sub_id="" if n == 0 else f"tool{n}", app=rng.choice(("omp", "", "make")))
                    for n in range(rng.randrange(4))
                ]
                for window_id in WINDOWS
            }
            with self.subTest(seed=seed, records=records):
                pushed, read = self.both(sidebar_kitty(), records)
                self.assertEqual(read, pushed)

    def test_more_agents_in_a_state_than_a_row_message_counts_show_the_same_count_on_both_paths(self) -> None:
        window_ids = range(SIDEBAR_ID + 1, SIDEBAR_ID + MAX_AGENT_COUNT + 2)  # one more than a count carries
        boss = kitty_boss([kitty_tab(1, "alpha", *window_ids)])
        dock_sidebar(boss.os_window_map[1], SIDEBAR_ID)
        pushed, read = self.both(boss, {window_id: [record("blocked")] for window_id in window_ids})
        self.assertEqual(read, pushed)
        capped = AgentMark(AgentState.BLOCKED, MAX_AGENT_COUNT)
        self.assertEqual(read, view_of((WorkspaceRow("alpha", 1, True, 1, agent=capped),)))


def many_workspaces(blocked: bool) -> list[OSWindow]:
    """kitty's `ls`: one OS window of more Workspaces than a row message holds, w1 (active) to w65, the Sidebar docked;
    w1's window holds a `blocked` record when `blocked`."""
    held = [record("blocked", kind="permission", app="omp")] if blocked else []
    docks = (sidebar_window(SIDEBAR_ID, program_status=[]),)
    first = tab(1, window(1, "w1", active=True, program_status=held), active=True, docks=docks)
    rest = [tab(n, window(n, f"w{n}", active=True, program_status=[])) for n in range(2, MAX_ROWS + 2)]
    return [os_window(1, first, *rest, focused=True)]


def many_rows(blocked: bool) -> tuple[WorkspaceRow, ...]:
    return tuple(
        WorkspaceRow(f"w{n}", n, n == 1, 1, agent=BLOCKED_1 if blocked and n == 1 else None)
        for n in range(1, MAX_ROWS + 2)
    )


class ReadInsteadOfPushTest(SidebarLoopCase):
    """The Sidebar's event loop reading kitty on a push it cannot show; kitty's listing changes after the start-up read.

    The ignored key "x" lets the loop take the preloaded push before its input ends.
    """

    def run_sidebar(self, transport: Transport, pushed: bytes) -> PipeScreen:
        return self.run_loop(sidebar_over(transport), typed=b"x", pushed=(pushed,))

    def test_a_workspace_with_a_blocked_agent_shows_its_mark_when_the_rows_did_not_fit_or_came_in_another_version(
        self,
    ) -> None:
        did_not_fit = encode_rows(many_rows(blocked=True))
        self.assertEqual(did_not_fit, ROWS_DID_NOT_FIT)
        pushes = {
            "rows that did not fit": did_not_fit,
            "another version": bytes([VERSION + 1]) + encode_rows(many_rows(blocked=True)[:1])[1:],
        }
        for name, pushed in pushes.items():
            with self.subTest(name):
                kitty = ListingsInTurn((many_workspaces(blocked=False), many_workspaces(blocked=True)))
                screen = self.run_sidebar(kitty, pushed)
                self.assertEqual(kitty.reads, 2)
                self.assertEqual(screen.views[0], view_of(many_rows(blocked=False)))
                self.assertEqual(screen.views[-1], view_of(many_rows(blocked=True)))


if __name__ == "__main__":
    unittest.main()
