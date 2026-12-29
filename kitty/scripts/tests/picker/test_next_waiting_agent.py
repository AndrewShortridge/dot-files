"""Next waiting agent over a fake Agent table, fake kitty windows across two OS windows and a fake go-to port: which
Agent it goes to, on to the next when pressed again, and that it opens the Agent picker, going nowhere, when no other
Agent waits; then run as the Picker kitten runs it in kitty, against kitty's Boss, starting no process, and opening the
Agent picker through the launcher over the float host's fake kitty as `ctrl+space A` opens it."""

from __future__ import annotations

import os
import subprocess
import unittest
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final
from unittest import mock

from float_fakes import OTHER_PANE_ID, OVERLAY_ID, PANE_ID, ActionRunningBoss, Kitty
from kitty_float.host import FLOAT_MARK, GAVE_WAY_MARK, KittyInternalsMissing
from kitty_workspaces.agent_state import AgentEntry
from kitty_workspaces.resumable_programs import NO_RESUMABLE_PROGRAMS
from kitty_workspaces_agents import AgentRecord, AgentState, AgentTable, agent_clock
from picker_fakes import (
    SWITCH_TO_BETA,
    BareBoss,
    FakeKittyWindow,
    FakeTabManager,
    FloatHost,
    RemoteWindowsBoss,
    Unreadable,
    WindowsBoss,
    float_windows,
    kitty_tab,
    run_reply,
)
from pickers import agents, launcher, next_waiting_agent
from pickers.launcher import AGENT_PICKER, SOURCES, World, open_picker, usage_store
from pickers.next_waiting_agent import NEXT_WAITING_AGENT, go_to_next
from pickers.source import PickerBoss
from program_status_probe import program_status_record
from which_key_live import LIVE_CONFIG

TARGET: Final = 1
"""The Target window: alpha's editor, in the first OS window."""
SIDEBAR: Final = 9
"""A dock of the first OS window, not of a tab: in no Workspace."""
CLOSED: Final = 42
"""A window the table still holds a record for, which kitty no longer has."""
NOW: Final = 100_000.0
"""A moment on the Agent table's clock."""
ERROR_TITLE: Final = "Picker failed"


def record(state: AgentState) -> AgentRecord:
    return AgentRecord(state, "permission" if state == AgentState.BLOCKED else None, "", "", "omp")


@dataclass(frozen=True)
class FakeAgentTable:
    """The Agent table's two reads."""

    held: Mapping[int, AgentRecord]
    entered: Mapping[int, float] = field(default_factory=dict[int, float])


def table(states: Mapping[int, tuple[AgentState, float]]) -> FakeAgentTable:
    """The table holding each window's (state, waited seconds) of `states`."""
    return FakeAgentTable(
        {window_id: record(state) for window_id, (state, _) in states.items()},
        {window_id: NOW - waited for window_id, (_, waited) in states.items()},
    )


@dataclass
class FakeGoTo:
    """The go-to port, recording each Agent gone to as (window id, Workspace); a window of `closing` is being
    destroyed, so going there answers False."""

    closing: frozenset[int] = frozenset()
    went: list[tuple[int, str | None]] = field(default_factory=list[tuple[int, str | None]])

    def go_to(self, agent: AgentEntry) -> bool:
        if agent.window_id in self.closing:
            return False
        self.went.append((agent.window_id, agent.workspace))
        return True


def kitty() -> list[FakeTabManager]:
    """Two OS windows. The first shows alpha's editor tab, the Target window and window 2, hosting the OS window's
    dock; its notes tab, window 3, is in beta. The second shows beta's logs tab, window 4, and has a scratch tab in no
    Workspace, window 5."""
    editor = kitty_tab(
        FakeKittyWindow(TARGET, "alpha"),
        FakeKittyWindow(2, "alpha"),
        active=TARGET,
        os_window_docks=(FakeKittyWindow(SIDEBAR),),
        tab_id=10,
    )
    notes = kitty_tab(FakeKittyWindow(3, "beta"), active=3, tab_id=11)
    logs = kitty_tab(FakeKittyWindow(4, "beta"), active=4, tab_id=20)
    scratch = kitty_tab(FakeKittyWindow(5), active=5, tab_id=21)
    return [FakeTabManager([editor, notes], editor, 1), FakeTabManager([logs, scratch], logs, 2)]


@dataclass
class FakeAgentPicker:
    """Opening the Agent picker over the Target window, counting the opens."""

    opens: int = 0

    def open(self) -> None:
        self.opens += 1


OPENED: Final = "the Agent picker"
"""What `went` lists for each open of the Agent picker."""


def went(states: Mapping[int, tuple[AgentState, float]], closing: frozenset[int] = frozenset()) -> list[object]:
    """Where the Command goes from the Target window with the table holding `states`, whether it opened the Agent
    picker, and what it answered."""
    go_to = FakeGoTo(closing)
    agent_picker = FakeAgentPicker()
    found = go_to_next(go_to, table(states), kitty(), TARGET, agent_picker.open)
    return [*go_to.went, *[OPENED] * agent_picker.opens, None if found is None else found.window_id]


BLOCKED: Final = AgentState.BLOCKED
ERROR: Final = AgentState.ERROR
DONE: Final = AgentState.DONE
WORKING: Final = AgentState.WORKING
IDLE: Final = AgentState.IDLE


class GoToNextTest(unittest.TestCase):
    def test_a_blocked_agent_in_another_workspace_is_gone_to_with_its_workspace(self) -> None:
        self.assertEqual(went({3: (BLOCKED, 60)}), [(3, "beta"), 3])

    def test_an_agent_in_another_os_window_is_gone_to(self) -> None:
        self.assertEqual(went({4: (DONE, 60), 2: (WORKING, 600)}), [(4, "beta"), 4])

    def test_an_agent_in_the_os_windows_dock_is_gone_to_in_no_workspace(self) -> None:
        self.assertEqual(went({SIDEBAR: (ERROR, 60)}), [(SIDEBAR, None), SIDEBAR])

    def test_the_longest_waiting_blocked_agent_is_gone_to_before_an_older_done_one(self) -> None:
        """The waiting order's rules are pinned case by case in test_waiting_order; this pins that the table's states
        and times reach it."""
        self.assertEqual(went({2: (BLOCKED, 5), 5: (BLOCKED, 240), 3: (DONE, 600)}), [(5, None), 5])

    def test_the_target_window_is_never_gone_to(self) -> None:
        cases: dict[str, tuple[dict[int, tuple[AgentState, float]], list[object]]] = {
            "the only blocked: the done": ({TARGET: (BLOCKED, 9000), 2: (DONE, 5)}, [(2, "alpha"), 2]),
            "the only Waiting agent: the Agent picker": (
                {TARGET: (BLOCKED, 9000), 2: (WORKING, 600)},
                [OPENED, None],
            ),
        }
        for name, (states, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(went(states), expected)

    def test_with_no_waiting_agent_nothing_is_gone_to_and_the_agent_picker_opens(self) -> None:
        self.assertEqual(went({2: (WORKING, 60), 3: (IDLE, 600)}), [OPENED, None])

    def test_with_nothing_held_no_window_is_read_and_the_agent_picker_opens(self) -> None:
        go_to = FakeGoTo()
        agent_picker = FakeAgentPicker()
        self.assertIsNone(go_to_next(go_to, FakeAgentTable({}), Unreadable(), TARGET, agent_picker.open))
        self.assertEqual((go_to.went, agent_picker.opens), ([], 1))

    def test_a_record_of_a_closed_window_is_never_gone_to(self) -> None:
        self.assertEqual(went({CLOSED: (BLOCKED, 9000), 2: (DONE, 60)}), [(2, "alpha"), 2])

    def test_a_window_being_destroyed_is_answered_with_nothing_gone_to_and_nothing_opened(self) -> None:
        """Another Agent did wait: its window went as the Command reached it, so no Picker opens either."""
        self.assertEqual(went({3: (BLOCKED, 60), 2: (DONE, 600)}, closing=frozenset({3})), [None])

    def test_successive_presses_move_on_and_a_seen_agent_starts_the_walk_again(self) -> None:
        """A (window 3) and D (window 5) blocked and unanswered, B (window 2) done and C (window 4) error. Each press runs
        from the window the last one went to; a done or error Agent gone to is Seen, so the table drops its record."""
        states = {3: (BLOCKED, 900), 5: (BLOCKED, 600), 2: (DONE, 300), 4: (ERROR, 60)}
        go_to = FakeGoTo()
        agent_picker = FakeAgentPicker()
        target = TARGET
        for _ in range(6):
            found = go_to_next(go_to, table(states), kitty(), target, agent_picker.open)
            if found is None:
                self.fail(f"nowhere to go after {go_to.went}")
            target = found.window_id
            if states[target][0] != BLOCKED:
                del states[target]
        self.assertEqual(go_to.went, [(3, "beta"), (5, None), (2, "alpha"), (3, "beta"), (5, None), (4, "beta")])
        self.assertEqual(agent_picker.opens, 0)


@contextmanager
def no_process_started() -> Generator[None]:
    """Every way to start a process, or read one's directory, fails the test while this lasts."""
    refused = mock.Mock(side_effect=AssertionError("Next waiting agent started or read a process"))
    with (
        mock.patch.object(subprocess, "Popen", refused),
        mock.patch.object(os, "posix_spawn", refused),
        mock.patch.object(os, "posix_spawnp", refused),
        mock.patch.object(os, "fork", refused),
        mock.patch.object(os, "forkpty", refused),
        mock.patch.object(os, "system", refused),
        mock.patch.object(os, "readlink", refused),
    ):
        yield


class AgentTableCase(unittest.TestCase):
    """Over the Agent table kitty's watcher keeps, as the Command and the Agent picker both read it."""

    def setUp(self) -> None:
        self.agents = AgentTable()
        self.enterContext(mock.patch.object(next_waiting_agent, "PROCESS_AGENTS", self.agents))
        self.enterContext(mock.patch.object(agents, "PROCESS_AGENTS", self.agents))

    def report(self, window_id: int, state: str, waited: float) -> None:
        """Window `window_id`'s agent reports `state`, which it entered `waited` seconds ago on the table's clock."""
        _ = self.agents.reported(window_id, [program_status_record(state, app="omp")], agent_clock() - waited)


class InKittyTest(AgentTableCase):
    """The Command run as `ctrl+space a` runs it: the Picker kitten's launcher given its argument, in kitty's Boss,
    over the Agent table kitty's watcher keeps. Going to an Agent loads no kitty internals, which this process lacks: a
    Picker opening would fail here."""

    def run_command(self, boss: PickerBoss) -> None:
        launcher.open_in_kitty(boss, TARGET, [NEXT_WAITING_AGENT], ERROR_TITLE, None)

    def test_it_goes_to_the_agent_switching_workspace_opening_nothing_and_starting_no_process(self) -> None:
        self.report(2, "done", 600)
        self.report(3, "blocked", 5)
        boss = RemoteWindowsBoss(float_windows(1, 2, 3, 4, 5), tab_managers=kitty())
        with no_process_started():
            self.run_command(boss)
        self.assertEqual(boss.log, [("focus", 3, True), SWITCH_TO_BETA, ("focus", 3, True)])
        self.assertEqual((boss.errors, boss.ran), ([], []))

    def test_a_boss_lacking_what_the_command_relies_on_is_named(self) -> None:
        relied_on = r", which next waiting agent \(scripts/pickers/next_waiting_agent\.py\) relies on$"
        cases = (
            (BareBoss(), r"^kitty has no `Boss\.all_tab_managers, Boss\.window_id_map/set_active_window, "),
            (WindowsBoss({}), r"^kitty has no `Boss\.call_remote_control`" + relied_on),
        )
        for boss, message in cases:
            with self.subTest(type(boss).__name__), self.assertRaisesRegex(KittyInternalsMissing, message):
                self.run_command(boss)

    def test_an_unknown_argument_lists_the_command_in_the_usage(self) -> None:
        boss = ActionRunningBoss({})
        launcher.open_in_kitty(boss, TARGET, ["next-agent"], ERROR_TITLE, None)
        ((title, message),) = boss.errors
        self.assertEqual(title, ERROR_TITLE)
        self.assertRegex(
            message, rf"^usage: picker_kitten\.py commands\|.*\|{NEXT_WAITING_AGENT} \(got \['next-agent'\]\)$"
        )


NEXT_WAITING_AGENT_KEY: Final = f"kitten {LIVE_CONFIG}/scripts/picker_kitten.py next-waiting-agent"
"""The action of `ctrl+space > a` (the Chord spec's `a`): Next waiting agent."""
AGENT_PICKER_KEY: Final = f"kitten {LIVE_CONFIG}/scripts/picker_kitten.py agents"
"""The action of `ctrl+space > A` (the Chord spec's `A`): the Agent picker's own chord."""


class FloatingKitty(FloatHost[RemoteWindowsBoss]):
    """A kitty whose float host is faked (float_fakes.Kitty): one tab holding the Target window, alpha's pane, and
    window 3 beside it, both in alpha; the binary installed in a temporary runtime dir. `ctrl+space a` and
    `ctrl+space A` run there as kitty runs the no-UI kitten inside `combine`, against the window they are pressed in."""

    def __init__(self, case: unittest.TestCase) -> None:
        kitty = Kitty()
        tab = kitty_tab(
            FakeKittyWindow(PANE_ID, "alpha"), FakeKittyWindow(OTHER_PANE_ID, "alpha"), active=PANE_ID, tab_id=10
        )
        tab_managers = [FakeTabManager([tab], tab, 1)]
        super().__init__(case, kitty, RemoteWindowsBoss(kitty.boss.window_id_map, tab_managers=tab_managers))
        self.boss.kittens[NEXT_WAITING_AGENT_KEY] = lambda window: self.press_next_waiting_agent(window.id)
        self.boss.kittens[AGENT_PICKER_KEY] = lambda window: self.press_agent_picker(window.id)
        usage = usage_store(self.runtime_dir / "cache", AGENT_PICKER)
        self.world = World(self.binary, str(self.runtime_dir), kitty.internals, usage, lambda: NOW, self._no_fork)
        self.worlds = 0
        """How many Worlds an open was given: one per Picker open, none for a go-to."""
        self.launched_without_forking = 0
        """How many floats were launched with kitty told not to fork (World.no_fork)."""

    @contextmanager
    def _no_fork(self) -> Generator[None]:
        before = len(self.kitty.launched)
        yield
        self.launched_without_forking += len(self.kitty.launched) - before

    def _make_world(self) -> World:
        self.worlds += 1
        return self.world

    def press_next_waiting_agent(self, target_window_id: int = PANE_ID) -> None:
        """`ctrl+space a` in window `target_window_id`, as the launcher runs it, the World made only when used."""
        launcher.run_next_waiting_agent(self.boss, target_window_id, self._make_world)

    def press_agent_picker(self, target_window_id: int = PANE_ID) -> None:
        """`ctrl+space A` in window `target_window_id`: the Agent picker opened by its own chord."""
        open_picker(self.boss, target_window_id, AGENT_PICKER, SOURCES[AGENT_PICKER], self._make_world())

    def launch(self) -> tuple[list[str], str]:
        """The last float's launch of this kitty's binary: kitty's launch arguments before the binary, and the row
        file's contents."""
        (*arguments, binary, row_file) = self.kitty.launched[-1]
        if binary != str(self.binary):
            raise AssertionError(f"launched {binary}, not the Picker's binary {self.binary}")
        return arguments, Path(row_file).read_text(encoding="utf-8")


Press = Callable[[FloatingKitty], None]
"""A key pressed in the Target window of a FloatingKitty."""
PRESSES: Final[Mapping[str, Press]] = {
    "ctrl+space a": FloatingKitty.press_next_waiting_agent,
    "ctrl+space A": FloatingKitty.press_agent_picker,
}
KEYS: Final[Mapping[str, str]] = {"ctrl+space a": NEXT_WAITING_AGENT_KEY, "ctrl+space A": AGENT_PICKER_KEY}
"""Each chord of PRESSES by the action the Leader chord runs for it."""


class NothingElseWaitsTest(AgentTableCase):
    """`ctrl+space a` with no Waiting agent other than the Target window: the Agent picker opens over the Target window
    through the launcher, as `ctrl+space A` opens it; with another, it goes there and no Picker opens. The Resumable
    programs' rules name no coding agent, so the Agent picker looks for none at rest and reads no window's process."""

    def setUp(self) -> None:
        super().setUp()
        self.enterContext(mock.patch.object(agents, "load_rules", return_value=NO_RESUMABLE_PROGRAMS))
        self.kitty = FloatingKitty(self)

    def assert_agent_picker_as_its_own_chord_opens_it(self) -> str:
        """The open float is the Agent picker over the Target window, launched without forking kitty, with the
        arguments and rows `ctrl+space A` pressed there gives it; nothing focused, switched or shown. Its row file."""
        arguments, rows = self.kitty.launch()
        self.assertEqual(arguments[:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
        self.assertEqual((self.kitty.worlds, self.kitty.launched_without_forking), (1, 1))
        self.assertEqual((self.kitty.boss.log, self.kitty.boss.errors), ([], []))
        own_chord = FloatingKitty(self)
        own_chord.press_agent_picker()
        self.assertEqual(own_chord.launch(), (arguments, rows))
        return rows

    def test_with_nothing_held_the_agent_picker_opens_on_its_empty_state(self) -> None:
        with no_process_started():
            self.kitty.press_next_waiting_agent()
        rows = self.assert_agent_picker_as_its_own_chord_opens_it()
        self.assertIn(f'"title":"{agents.TITLE}","placeholder":"{agents.PLACEHOLDER}"', rows)
        self.assertTrue(rows.endswith('"rows":[]}\n'), rows)

    def test_with_no_waiting_agent_the_agent_picker_opens_listing_the_agents(self) -> None:
        self.report(OTHER_PANE_ID, "working", 600)
        self.kitty.press_next_waiting_agent()
        rows = self.assert_agent_picker_as_its_own_chord_opens_it()
        self.assertIn('"working 10m"', rows)

    def test_with_the_target_window_the_only_waiting_agent_the_agent_picker_opens_and_enter_goes_as_in_it(
        self,
    ) -> None:
        self.report(PANE_ID, "blocked", 9000)
        self.report(OTHER_PANE_ID, "working", 600)
        with no_process_started():
            self.kitty.press_next_waiting_agent()
        rows = self.assert_agent_picker_as_its_own_chord_opens_it()
        self.assertLess(rows.index('"blocked 2h30m"'), rows.index('"working 10m"'), "the waiting order")
        self.kitty.reply(run_reply(1))  # Enter on row 1
        # The Picker hands the Target window back (no OS window raised), then the row focuses the Agent's window.
        self.assertEqual(self.kitty.boss.log, [("focus", PANE_ID, False), ("focus", OTHER_PANE_ID, True)])
        self.assertEqual((self.kitty.boss.errors, self.kitty.row_files()), ([], []))

    def test_with_another_waiting_agent_it_goes_there_and_no_picker_opens(self) -> None:
        self.report(PANE_ID, "blocked", 9000)
        self.report(OTHER_PANE_ID, "done", 60)
        self.kitty.press_next_waiting_agent()
        self.assertEqual(self.kitty.boss.log, [("focus", OTHER_PANE_ID, True)])
        self.assertEqual((self.kitty.kitty.launched, self.kitty.worlds, self.kitty.boss.errors), ([], 0, []))

    def test_its_key_or_the_agent_pickers_pressed_in_it_closes_it_opening_nothing(self) -> None:
        """Opened by either key, the Leader chord pressed in it then either key there: the float Kind is the Agent
        picker's alike, so it toggles as when opened by its own chord."""
        for opened_by, press in PRESSES.items():
            for pressed, key in KEYS.items():
                with self.subTest(opened_by=opened_by, pressed=pressed):
                    kitty = FloatingKitty(self)
                    press(kitty)
                    target = kitty.press_leader(OVERLAY_ID)  # ctrl+space in the Agent picker
                    kitty.run_chord(target, key)
                    self.assertEqual(len(kitty.kitty.launched), 1, "the Agent picker, then nothing")
                    self.assertEqual(kitty.row_files(), [])
                    self.assertNotIn(FLOAT_MARK, vars(kitty.kitty.tab))
                    self.assertNotIn(GAVE_WAY_MARK, vars(kitty.kitty.pane))
                    # The press hands the Target window back (no OS window raised); nothing focuses after it.
                    self.assertEqual((kitty.boss.log, kitty.boss.errors), ([("focus", PANE_ID, False)], []))

    def test_its_key_pressed_in_it_once_another_agent_waits_goes_there(self) -> None:
        self.kitty.press_next_waiting_agent()
        target = self.kitty.press_leader(OVERLAY_ID)  # ctrl+space in the Agent picker
        self.report(OTHER_PANE_ID, "blocked", 5)
        self.kitty.run_chord(target, NEXT_WAITING_AGENT_KEY)
        # The press hands the Target window back (no OS window raised), then the chord focuses the Agent's window.
        self.assertEqual(self.kitty.boss.log, [("focus", PANE_ID, False), ("focus", OTHER_PANE_ID, True)])
        self.assertEqual((len(self.kitty.kitty.launched), self.kitty.boss.errors), (1, []))


if __name__ == "__main__":
    unittest.main()
