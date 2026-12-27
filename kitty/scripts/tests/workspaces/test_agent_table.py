"""Agent table: it follows what kitty tells the watcher of each window's records, and never holds a state kitty dropped;
it keeps the time each window entered its state, on the clock it is given."""

from __future__ import annotations

import io
import os
import random
import unittest
from contextlib import redirect_stderr
from dataclasses import dataclass, field
from typing import Final

from kitty_workspaces.fakes import FakeClock
from kitty_workspaces_agents import AgentRecord, AgentState, AgentTable, StateChange
from program_status_probe import ProgramStatusRecord
from program_status_probe import program_status_record as record

URGENCY: Final = {"idle": 0, "working": 1, "done": 2, "error": 3, "blocked": 4}
"""kitty 0.51.1's `program_status.URGENCY`, by state word."""


def held(state: str, *, kind: str | None = None, app: str = "", msg: str = "", title: str = "") -> AgentRecord:
    return AgentRecord(AgentState[state.upper()], kind, msg, title, app)


class AgentTableTest(unittest.TestCase):
    def setUp(self) -> None:
        self.table = AgentTable()

    def test_a_report_is_held_with_its_state_kind_message_title_and_app(self) -> None:
        self.table.reported(
            7, [record("blocked", kind="permission", app="omp", msg="Allow Bash", title="omp: kitty")], 0.0
        )
        expected = held("blocked", kind="permission", app="omp", msg="Allow Bash", title="omp: kitty")
        self.assertEqual(dict(self.table.held), {7: expected})

    def test_a_window_holds_its_most_urgent_record_sub_records_included(self) -> None:
        self.table.reported(
            7,
            [
                record("working", app="omp"),
                record("blocked", sub_id="tool", kind="question", app="omp", msg="Which branch?"),
                record("done", sub_id="tool/x", app="omp"),
            ],
            0.0,
        )
        self.assertEqual(self.table.held[7], held("blocked", kind="question", app="omp", msg="Which branch?"))

    def test_between_equally_urgent_records_the_one_listed_last_is_held(self) -> None:
        # kitty lists a window's records least recently changed first, and shows the most recently changed one.
        self.table.reported(7, [record("done", msg="first"), record("done", sub_id="a", msg="latest")], 0.0)
        self.assertEqual(self.table.held[7], held("done", msg="latest"))

    def test_any_reporting_program_is_held_whatever_its_app(self) -> None:
        self.table.reported(1, [record("blocked", app="terraform")], 0.0)
        self.table.reported(2, [record("working")], 0.0)
        self.assertEqual(dict(self.table.held), {1: held("blocked", app="terraform"), 2: held("working")})

    def test_an_idle_record_is_held_as_idle(self) -> None:
        self.table.reported(7, [record("idle", app="omp")], 0.0)
        self.assertEqual(dict(self.table.held), {7: held("idle", app="omp")})

    def test_a_window_whose_records_kitty_dropped_holds_nothing(self) -> None:
        self.table.reported(7, [record("working")], 0.0)
        self.table.reported(8, [record("done")], 0.0)
        self.table.reported(7, [], 0.0)
        self.assertEqual(dict(self.table.held), {8: held("done")})

    def test_a_closed_window_holds_nothing(self) -> None:
        self.table.reported(7, [record("blocked")], 0.0)
        self.table.reported(8, [record("done")], 0.0)
        self.table.closed(7)
        self.table.closed(99)
        self.assertEqual(dict(self.table.held), {8: held("done")})

    def test_a_blocked_record_kitty_keeps_after_seen_stays_held(self) -> None:
        self.table.reported(7, [record("done", sub_id="a"), record("blocked", msg="Allow?")], 0.0)
        self.table.reported(7, [record("blocked", msg="Allow?")], 0.0)  # Seen: kitty dropped done only
        self.assertEqual(self.table.held[7], held("blocked", msg="Allow?"))

    def test_a_changed_message_or_kind_is_held_in_place_of_the_old(self) -> None:
        self.table.reported(7, [record("blocked", kind="permission", msg="Allow Bash?")], 0.0)
        self.table.reported(7, [record("blocked", kind="question", msg="Which branch?")], 0.0)
        self.assertEqual(self.table.held[7], held("blocked", kind="question", msg="Which branch?"))


class EnteredTest(unittest.TestCase):
    """The time each window entered its Agent state: the `now` of the report that changed its state, and nothing else."""

    def setUp(self) -> None:
        self.table = AgentTable()

    def test_a_first_report_is_entered_at_its_time(self) -> None:
        self.table.reported(7, [record("blocked")], 100.0)
        self.table.reported(8, [record("idle")], 105.0)
        self.assertEqual(dict(self.table.entered), {7: 100.0, 8: 105.0})

    def test_the_time_restarts_on_each_change_of_state(self) -> None:
        # Blocked, answered, worked, finished: the time is the time since it finished.
        self.table.reported(7, [record("blocked", kind="permission", msg="Allow Bash?")], 0.0)
        self.table.reported(7, [record("working")], 10.0)
        self.table.reported(7, [record("done")], 70.0)
        self.assertEqual(dict(self.table.entered), {7: 70.0})

    def test_the_time_holds_whatever_else_changes_in_the_same_state(self) -> None:
        same_state = {
            "a reworded question of another kind": (
                [record("blocked", kind="permission", msg="Allow Bash?")],
                [record("blocked", kind="question", msg="Which branch?")],
            ),
            "progress": ([record("working", progress=10)], [record("working", progress=20)]),
            "another record of the same state now the most urgent": (
                [record("done", msg="first")],
                [record("done", msg="first"), record("done", sub_id="a", msg="latest")],
            ),
            "a less urgent sub-record came": ([record("blocked")], [record("blocked"), record("working", sub_id="a")]),
        }
        for name, (first, then) in same_state.items():
            with self.subTest(name):
                table = AgentTable()
                table.reported(7, first, 0.0)
                table.reported(7, then, 30.0)
                self.assertEqual(dict(table.entered), {7: 0.0})

    def test_an_identical_report_changes_nothing(self) -> None:
        self.table.reported(7, [record("blocked", kind="permission", msg="Allow?")], 0.0)
        self.assertIsNone(self.table.reported(7, [record("blocked", kind="permission", msg="Allow?")], 50.0))
        self.assertEqual(dict(self.table.held), {7: held("blocked", kind="permission", msg="Allow?")})
        self.assertEqual(dict(self.table.entered), {7: 0.0})

    def test_seen_keeps_the_time_when_the_state_stays_and_restarts_it_when_the_state_changes(self) -> None:
        self.table.reported(7, [record("done", sub_id="a"), record("blocked")], 0.0)
        self.table.reported(8, [record("working", sub_id="a"), record("done")], 0.0)
        # Seen: kitty dropped done; window 7 stays blocked, window 8 is working again.
        self.table.reported(7, [record("blocked")], 40.0)
        self.table.reported(8, [record("working", sub_id="a")], 40.0)
        self.assertEqual(dict(self.table.entered), {7: 0.0, 8: 40.0})

    def test_a_clear_drops_the_time_and_a_later_report_enters_afresh(self) -> None:
        self.table.reported(7, [record("blocked")], 0.0)
        self.table.reported(7, [], 20.0)
        self.assertEqual(dict(self.table.entered), {})
        self.table.reported(7, [record("blocked")], 30.0)
        self.assertEqual(dict(self.table.entered), {7: 30.0})

    def test_a_close_drops_the_time(self) -> None:
        self.table.reported(7, [record("blocked")], 0.0)
        self.table.reported(8, [record("done")], 5.0)
        self.table.closed(7)
        self.assertEqual(dict(self.table.entered), {8: 5.0})

    def test_a_report_it_cannot_read_drops_the_time_with_the_state(self) -> None:
        self.table.reported(7, [record("done")], 0.0)
        with redirect_stderr(io.StringIO()):
            self.table.reported(7, [record("waiting")], 10.0)
        self.assertEqual(dict(self.table.entered), {})


class StateChangeTest(unittest.TestCase):
    """What `reported` answers: the window's change of Agent state, the one thing a notification is raised on."""

    def setUp(self) -> None:
        self.table = AgentTable()

    def test_a_first_report_is_a_change_from_no_state(self) -> None:
        change = self.table.reported(7, [record("blocked", kind="permission", msg="Allow?")], 0.0)
        self.assertEqual(change, StateChange(None, held("blocked", kind="permission", msg="Allow?")))

    def test_a_report_keeping_the_state_is_no_change_whatever_else_it_changes(self) -> None:
        self.table.reported(7, [record("blocked", kind="permission", msg="Allow Bash?")], 0.0)
        same_state = {
            "identical": [record("blocked", kind="permission", msg="Allow Bash?")],
            "another message": [record("blocked", kind="permission", msg="Allow Edit?")],
            "another kind": [record("blocked", kind="question", msg="Allow Edit?")],
            "progress": [record("blocked", kind="question", msg="Allow Edit?", progress=50)],
            "a less urgent sub-record": [record("blocked", kind="question"), record("done", sub_id="a")],
        }
        for name, records in same_state.items():
            with self.subTest(name):
                self.assertIsNone(self.table.reported(7, records, 0.0))

    def test_another_state_is_a_change_from_the_old_one_to_the_new_record(self) -> None:
        self.table.reported(7, [record("blocked")], 0.0)
        self.assertEqual(
            self.table.reported(7, [record("working")], 0.0), StateChange(AgentState.BLOCKED, held("working"))
        )
        self.assertEqual(
            self.table.reported(7, [record("working"), record("done", sub_id="a", msg="ok")], 0.0),
            StateChange(AgentState.WORKING, held("done", msg="ok")),
        )

    def test_dropped_records_are_a_change_to_no_state_and_nothing_held_stays_none(self) -> None:
        self.table.reported(7, [record("done")], 0.0)
        self.assertEqual(self.table.reported(7, [], 0.0), StateChange(AgentState.DONE, None))
        self.assertIsNone(self.table.reported(7, [], 0.0))
        self.assertIsNone(self.table.reported(8, [], 0.0))


class NotificationTest(unittest.TestCase):
    """The id of a window's waiting notification: held while it is up, handed back once, by the window's next change
    of state or its close."""

    def setUp(self) -> None:
        self.table = AgentTable()
        self.table.reported(7, [record("blocked")], 0.0)
        self.table.notified(7, 5)

    def test_the_next_change_of_state_hands_it_back_once(self) -> None:
        self.assertIsNone(self.table.reported(7, [record("blocked", msg="Allow Edit?")], 0.0), "the state stayed")
        self.assertEqual(
            self.table.reported(7, [record("working")], 0.0), StateChange(AgentState.BLOCKED, held("working"), 5)
        )
        self.assertEqual(self.table.reported(7, [], 0.0), StateChange(AgentState.WORKING, None))
        self.assertIsNone(self.table.closed(7))

    def test_a_clear_hands_it_back(self) -> None:
        self.assertEqual(self.table.reported(7, [], 0.0), StateChange(AgentState.BLOCKED, None, 5))

    def test_a_close_hands_it_back_once(self) -> None:
        self.assertEqual(self.table.closed(7), 5)
        self.assertIsNone(self.table.closed(7))
        self.assertEqual(self.table.reported(7, [record("done")], 0.0), StateChange(None, held("done")))

    def test_each_window_holds_its_own(self) -> None:
        self.table.reported(8, [record("done")], 0.0)
        self.table.notified(8, 6)
        self.assertEqual(self.table.closed(8), 6)
        self.assertIsNone(self.table.closed(9))
        self.assertEqual(self.table.closed(7), 5)


class UnreadableReportTest(unittest.TestCase):
    """What kitty tells the watcher changed shape: such records are left out, the reason said once on stderr."""

    def test_records_it_cannot_read_are_left_out_and_said_once(self) -> None:
        cases: dict[str, object] = {
            "not a list": {"state": "blocked"},
            "a record not a dict": ["blocked"],
            "no state": [{"id": "", "kind": None, "app": "", "title": "", "msg": ""}],
            "an unknown state": [record("waiting")],
            "a state not a string": [{**record("blocked"), "state": 4}],
            "a kind not a string": [{**record("blocked"), "kind": 1}],
            "no message": [{"id": "", "state": "blocked", "kind": None, "app": "", "title": ""}],
        }
        for name, records in cases.items():
            with self.subTest(name):
                table = AgentTable()
                table.reported(7, [record("done")], 0.0)
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    table.reported(7, records, 0.0)
                    table.reported(8, records, 0.0)
                self.assertEqual(dict(table.held), {}, "a state it cannot read is never held, nor the dropped one")
                self.assertEqual(stderr.getvalue().count("program status records changed"), 1)

    def test_the_records_it_can_read_still_count(self) -> None:
        table = AgentTable()
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            table.reported(7, [record("waiting"), record("done", sub_id="a")], 0.0)
        self.assertEqual(dict(table.held), {7: held("done")})
        self.assertIn("'waiting'", stderr.getvalue())


@dataclass
class Model:
    """The plain model: each window's whole list of records, as kitty keeps it, and the time its state was entered."""

    records: dict[int, list[ProgramStatusRecord]] = field(default_factory=dict[int, list[ProgramStatusRecord]])
    entered: dict[int, float] = field(default_factory=dict[int, float])
    notified: dict[int, int] = field(default_factory=dict[int, int])
    """The id of each window's notification up."""
    raised: int = 0
    """How many notifications were raised, their ids 1 to `raised`."""
    handed_back: list[int] = field(default_factory=list[int])
    """Each id the table handed back for good (not kept up), in order."""


class DifferentialTest(unittest.TestCase):
    """Random reports (multi-record lists), kitty's clears and window closes, on a fake clock moving by random steps,
    against a plain model; after a change of state, a notification raised, kept or none, as the watcher holds it.

    The model keeps each window's whole list, as kitty does, and its most urgent record is the last listed of the
    highest urgency; a report whose most urgent state differs from the one before enters it at the clock's time, and a
    clear or close forgets it. After every step the table holds exactly the model's most urgent records and their
    times: never a state kitty has dropped, never a window kitty closed, never a time restarted without a change of
    state. Each notification id comes back exactly once, with the window's next change of state or its close.
    """

    SEED = int(os.environ.get("AGENT_TABLE_SEED", "2026122102"))
    WINDOWS: Final = (1, 2, 3, 4)

    def test_the_table_does_what_the_plain_model_does(self) -> None:
        rng = random.Random(self.SEED)
        for case in range(200):
            with self.subTest(seed=self.SEED, case=case):
                self.run_case(rng, f"seed {self.SEED} (AGENT_TABLE_SEED), case {case}")

    def run_case(self, rng: random.Random, name: str) -> None:
        table = AgentTable()
        model = Model()
        clock = FakeClock()
        steps: list[str] = []
        for _ in range(30):
            clock.now += rng.choice((0.0, 0.5, 1.0, 59.0, 60.0, 3600.0))
            steps.append(self.random_step(rng, table, model, clock(), f"{name}, after {steps}"))
            expected = {window_id: self.most_urgent(records) for window_id, records in model.records.items() if records}
            self.assertEqual(dict(table.held), expected, f"{name}, after {steps}")
            self.assertEqual(dict(table.entered), model.entered, f"{name}, after {steps}")
        for window_id in self.WINDOWS:
            self.close(table, model, window_id, f"{name}, after {steps}, then close {window_id}")
        expected_ids = list(range(1, model.raised + 1))
        self.assertEqual(sorted(model.handed_back), expected_ids, f"{name}: not each id back once, after {steps}")

    def random_step(self, rng: random.Random, table: AgentTable, model: Model, now: float, name: str) -> str:
        """One random step on both at `now`, checking the change of state a report answers; what it was."""
        window_id = rng.choice(self.WINDOWS)
        step = rng.choice(("report", "report", "report", "clear", "close"))
        if step == "close":
            self.close(table, model, window_id, f"{name}, then close {window_id}")
            model.records.pop(window_id, None)
            model.entered.pop(window_id, None)
            return f"close {window_id} at {now}"
        records = [] if step == "clear" else self.random_records(rng)
        before = self.most_urgent(model.records[window_id]) if model.records.get(window_id) else None
        after = self.most_urgent(records) if records else None
        was = None if before is None else before.state
        changed = was != (None if after is None else after.state)
        notification = model.notified.pop(window_id, None) if changed else None
        expected = StateChange(was, after, notification) if changed else None
        step_name = f"{window_id} at {now}: {[(r['id'], r['state'], r['msg']) for r in records]}"
        self.assertEqual(table.reported(window_id, records, now), expected, f"{name}, then {step_name}")
        model.records[window_id] = records
        if after is None:
            model.entered.pop(window_id, None)
        elif before is None or before.state != after.state:
            model.entered[window_id] = now
        if changed:
            step_name += self.random_notification(rng, table, model, window_id, notification)
        return step_name

    def close(self, table: AgentTable, model: Model, window_id: int, name: str) -> None:
        """Close window `window_id` on the table, checking it hands back the notification the model has up, if any."""
        notification = model.notified.pop(window_id, None)
        self.assertEqual(table.closed(window_id), notification, name)
        if notification is not None:
            model.handed_back.append(notification)

    @staticmethod
    def random_notification(
        rng: random.Random, table: AgentTable, model: Model, window_id: int, handed: int | None
    ) -> str:
        """After a change of state of window `window_id` that handed back `handed`: as the watcher holds the waiting
        notification's answer, a new id, the one handed back kept, or none (withdrawn, or none up); what it was."""
        answer = rng.choice(("new", "kept", "none"))
        notification = handed if answer == "kept" else None
        if answer == "new":
            model.raised += 1
            notification = model.raised
        if handed is not None and notification != handed:
            model.handed_back.append(handed)
        if notification is None:
            return ""
        table.notified(window_id, notification)
        model.notified[window_id] = notification
        return f", notified {notification}"

    @staticmethod
    def random_records(rng: random.Random) -> list[ProgramStatusRecord]:
        sub_ids = rng.sample(["", "a", "a/b", "c"], rng.randrange(1, 4))
        return [
            record(rng.choice(list(URGENCY)), sub_id=sub_id, app=rng.choice(("", "omp")), msg=rng.choice(("m", "n")))
            for sub_id in sub_ids
        ]

    @staticmethod
    def most_urgent(records: list[ProgramStatusRecord]) -> AgentRecord:
        top = max(URGENCY[r["state"]] for r in records)
        last = [r for r in records if URGENCY[r["state"]] == top][-1]
        return held(last["state"], app=last["app"], msg=last["msg"])


if __name__ == "__main__":
    unittest.main()
