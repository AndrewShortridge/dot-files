"""Waiting order: Agent entries in the order they want you. `blocked` first, then `error` and `done` together, then
`working`, then `idle`; the longest wait first within each, an Agent with no time after those with one. And Next waiting
agent's walk over it: the first Waiting agent after the Target window, wrapping at the end; the first of the order when
the Target window is not a Waiting agent; never the Target window."""

from __future__ import annotations

import os
import random
import unittest
from typing import Final

from kitty_workspaces.agent_state import AgentEntry, window_entry
from kitty_workspaces.waiting_order import next_waiting_agent, waiting_order
from kitty_workspaces_agents import AgentRecord, AgentState

NOW: Final = 100_000.0
"""A moment on the Agent table's clock."""
GROUPS: Final = [["blocked"], ["error", "done"], ["working"], ["idle"]]
"""The waiting order's groups, the first first, in kitty's words."""
STATES: Final = [state for group in GROUPS for state in group]
TARGET: Final = 1
"""The Target window."""


def agent(window_id: int, state: str, entered: float | None) -> AgentEntry:
    """The Agent of window `window_id`, in `state` since `entered`."""
    record = AgentRecord(AgentState[state.upper()], None, "", "", "omp")
    return window_entry(window_id, record, window_id, "alpha", entered=entered)


def ids(entries: tuple[AgentEntry, ...]) -> list[int]:
    return [entry.window_id for entry in entries]


class OrderTest(unittest.TestCase):
    def test_every_case_reads_in_the_waiting_order(self) -> None:
        cases: dict[str, tuple[list[AgentEntry], list[int]]] = {
            "no entry": ([], []),
            "blocked 2m before done 10m and error 5m, done and error by age": (
                [agent(3, "error", NOW - 300), agent(2, "done", NOW - 600), agent(1, "blocked", NOW - 120)],
                [1, 2, 3],
            ),
            "two blocked, the older first": (
                [agent(1, "blocked", NOW - 5), agent(2, "blocked", NOW - 240)],
                [2, 1],
            ),
            "two blocked given older first stay so": (
                [agent(2, "blocked", NOW - 240), agent(1, "blocked", NOW - 5)],
                [2, 1],
            ),
            "an older done before an error": (
                [agent(1, "error", NOW - 60), agent(2, "done", NOW - 600)],
                [2, 1],
            ),
            "an older error before a done": (
                [agent(1, "done", NOW - 60), agent(2, "error", NOW - 600)],
                [2, 1],
            ),
            "error and done interleaved by age": (
                [
                    agent(1, "done", NOW - 10),
                    agent(2, "error", NOW - 20),
                    agent(3, "done", NOW - 30),
                    agent(4, "error", NOW - 40),
                ],
                [4, 3, 2, 1],
            ),
            "any blocked before an older error or done": (
                [agent(1, "done", NOW - 7200), agent(2, "error", NOW - 3600), agent(3, "blocked", NOW)],
                [3, 1, 2],
            ),
            "working after every Waiting agent, idle last, whatever their ages": (
                [
                    agent(1, "idle", NOW - 9000),
                    agent(2, "working", NOW - 8000),
                    agent(3, "done", NOW - 5),
                    agent(4, "blocked", NOW - 1),
                    agent(5, "error", NOW - 3),
                ],
                [4, 3, 5, 2, 1],
            ),
            "working by age": (
                [agent(1, "working", NOW - 120), agent(2, "working", NOW - 7200)],
                [2, 1],
            ),
            "idle by age": (
                [agent(1, "idle", NOW - 60), agent(2, "idle", NOW - 3900)],
                [2, 1],
            ),
            "a blocked with no time after those with one": (
                [agent(1, "blocked", None), agent(2, "blocked", NOW - 5), agent(3, "done", NOW - 600)],
                [2, 1, 3],
            ),
            "an error or done with no time after those with one": (
                [
                    agent(1, "done", None),
                    agent(2, "error", NOW - 5),
                    agent(3, "done", NOW - 9),
                    agent(4, "working", 0.0),
                ],
                [3, 2, 1, 4],
            ),
            "a working with no time after those with one": (
                [agent(1, "working", None), agent(2, "working", NOW), agent(3, "idle", NOW - 9000)],
                [2, 1, 3],
            ),
            "an idle with no time after those with one": (
                [agent(1, "idle", None), agent(2, "idle", NOW)],
                [2, 1],
            ),
            "equal times keep the order given": (
                [agent(3, "done", NOW - 60), agent(1, "error", NOW - 60), agent(2, "done", NOW - 60)],
                [3, 1, 2],
            ),
            "no time at all keeps the order given within each group": (
                [
                    agent(5, "idle", None),
                    agent(4, "done", None),
                    agent(3, "blocked", None),
                    agent(2, "error", None),
                    agent(1, "blocked", None),
                ],
                [3, 1, 4, 2, 5],
            ),
        }
        for name, (entries, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(ids(waiting_order(entries)), expected)

    def test_the_order_takes_entries_from_anywhere_not_only_windows_of_a_workspace(self) -> None:
        record = AgentRecord(AgentState.BLOCKED, "permission", "", "", "terraform")
        elsewhere = AgentEntry("remote:a", record, 0, 0, None, entered=NOW - 300)
        here = agent(1, "blocked", NOW - 5)
        self.assertEqual(waiting_order(iter([here, elsewhere])), (elsewhere, here))


class DifferentialTest(unittest.TestCase):
    """Random entry lists against a plain model: each group in turn, its timed entries by time, then its untimed ones,
    each in the order given."""

    SEED = int(os.environ.get("WAITING_ORDER_SEED", "2026122114"))

    def test_the_waiting_order_does_what_the_plain_model_does(self) -> None:
        rng = random.Random(self.SEED)
        for case in range(500):
            entries = [
                agent(window_id, rng.choice(STATES), rng.choice([None, 0.0, 10.0, 20.0, 30.0]))
                for window_id in range(1, rng.randrange(0, 13) + 1)
            ]
            shown = [(entry.window_id, entry.record.state.name.lower(), entry.entered) for entry in entries]
            with self.subTest(seed=self.SEED, case=case):
                self.assertEqual(
                    ids(waiting_order(entries)),
                    self.model(entries),
                    f"seed {self.SEED} (WAITING_ORDER_SEED), case {case}: entries {shown}",
                )

    @staticmethod
    def model(entries: list[AgentEntry]) -> list[int]:
        """Group by group: the entries with a time, earliest first (equal times as given), then those without."""
        order: list[int] = []
        for group in GROUPS:
            members = [entry for entry in entries if entry.record.state.name.lower() in group]
            timed = [(entry.entered, entry.window_id) for entry in members if entry.entered is not None]
            for _ in range(len(timed)):
                earliest = min(timed, key=lambda pair: pair[0])
                order.append(earliest[1])
                timed.remove(earliest)
            order.extend(entry.window_id for entry in members if entry.entered is None)
        return order


class NextWaitingAgentTest(unittest.TestCase):
    def test_every_case_walks_to_the_waiting_agent_after_the_target_window(self) -> None:
        cases: dict[str, tuple[list[AgentEntry], int | None]] = {
            "no entry": ([], None),
            "only working and idle Agents": ([agent(2, "working", NOW - 600), agent(3, "idle", NOW - 900)], None),
            "a blocked before an older done or error": (
                [agent(2, "done", NOW - 7200), agent(3, "error", NOW - 3600), agent(4, "blocked", NOW - 5)],
                4,
            ),
            "the longest blocked wait": ([agent(2, "blocked", NOW - 5), agent(3, "blocked", NOW - 240)], 3),
            "error and done by age": ([agent(2, "done", NOW - 60), agent(3, "error", NOW - 600)], 3),
            "the Target window first in the order: the second": (
                [agent(TARGET, "blocked", NOW - 900), agent(2, "blocked", NOW - 5), agent(3, "done", NOW - 600)],
                2,
            ),
            "the Target window first of three blocked: the second, not the third": (
                [agent(TARGET, "blocked", NOW - 900), agent(2, "blocked", NOW - 60), agent(3, "blocked", NOW - 5)],
                2,
            ),
            "the Target window in the middle: the one after it": (
                [agent(2, "blocked", NOW - 900), agent(TARGET, "blocked", NOW - 60), agent(3, "done", NOW - 600)],
                3,
            ),
            "the Target window in the middle, a working Agent after it: the next Waiting agent": (
                [
                    agent(2, "blocked", NOW - 900),
                    agent(TARGET, "blocked", NOW - 60),
                    agent(3, "working", NOW - 9000),
                    agent(4, "error", NOW - 30),
                ],
                4,
            ),
            "the Target window last: wraps to the first": (
                [agent(2, "blocked", NOW - 900), agent(3, "done", NOW - 600), agent(TARGET, "done", NOW - 60)],
                2,
            ),
            "the Target window a working Agent: the first": (
                [agent(2, "blocked", NOW - 60), agent(3, "done", NOW - 600), agent(TARGET, "working", NOW - 900)],
                2,
            ),
            "the Target window an idle Agent: the first": (
                [agent(TARGET, "idle", NOW - 9000), agent(2, "error", NOW - 60), agent(3, "done", NOW - 600)],
                3,
            ),
            "the Target window alone: none": ([agent(TARGET, "blocked", NOW - 900)], None),
            "the Target window the only blocked: the done": (
                [agent(TARGET, "blocked", NOW - 900), agent(2, "done", NOW - 5), agent(3, "working", NOW - 600)],
                2,
            ),
            "the Target window the only Waiting agent: none": (
                [agent(TARGET, "blocked", NOW - 900), agent(2, "working", NOW - 600), agent(3, "idle", NOW - 60)],
                None,
            ),
            "the Target window absent: the first": ([agent(2, "error", NOW - 60), agent(3, "done", NOW - 600)], 3),
            "a working or idle Agent never, however long it waited": (
                [agent(2, "idle", NOW - 9000), agent(3, "working", NOW - 8000), agent(4, "done", NOW)],
                4,
            ),
        }
        for name, (entries, expected) in cases.items():
            with self.subTest(name):
                found = next_waiting_agent(waiting_order(entries), TARGET)
                self.assertEqual(None if found is None else found.window_id, expected)

    def test_successive_presses_visit_a_d_b_a_d_c(self) -> None:
        """A and D blocked and unanswered, B done and C error: each press starts from where the last one went, and a
        done or error Agent gone to is Seen, so it leaves the order. Nothing but the order and the Target window passes
        from one press to the next."""
        a, d, b, c = 2, 3, 4, 5
        entries = [
            agent(c, "error", NOW - 60),
            agent(b, "done", NOW - 300),
            agent(d, "blocked", NOW - 600),
            agent(a, "blocked", NOW - 900),
        ]
        seen = {AgentState.DONE, AgentState.ERROR}
        target = TARGET
        visited: list[int] = []
        for _ in range(6):
            found = next_waiting_agent(waiting_order(entries), target)
            if found is None:
                self.fail(f"nowhere to go after {visited}")
            visited.append(found.window_id)
            target = found.window_id
            entries = [entry for entry in entries if entry.window_id != target or entry.record.state not in seen]
        self.assertEqual(visited, [a, d, b, a, d, c])


class NextWaitingAgentDifferentialTest(unittest.TestCase):
    """Random orders against a plain model: the Waiting agents of the order rotated to start after the Target window,
    the Target window dropped; the first of them."""

    SEED = int(os.environ.get("NEXT_WAITING_AGENT_SEED", "2026122118"))

    def test_the_walk_does_what_the_plain_model_does(self) -> None:
        rng = random.Random(self.SEED)
        for case in range(500):
            order = [agent(window_id, rng.choice(STATES), None) for window_id in range(2, rng.randrange(0, 9) + 2)]
            if rng.random() < 0.5:
                order.insert(rng.randrange(0, len(order) + 1), agent(TARGET, rng.choice(STATES), None))
            shown = [(entry.window_id, entry.record.state.name.lower()) for entry in order]
            found = next_waiting_agent(iter(order), TARGET)
            went_to = None if found is None else found.window_id
            with self.subTest(seed=self.SEED, case=case):
                message = f"seed {self.SEED} (NEXT_WAITING_AGENT_SEED), case {case}: order {shown}"
                self.assertEqual(went_to, self.model(order), message)
                self.assertNotEqual(went_to, TARGET, message)

    @staticmethod
    def model(order: list[AgentEntry]) -> int | None:
        waiting = [entry.window_id for entry in order if entry.record.state.name.lower() in GROUPS[0] + GROUPS[1]]
        if TARGET in waiting:
            place = waiting.index(TARGET)
            waiting = waiting[place + 1 :] + waiting[:place]
        return waiting[0] if waiting else None


if __name__ == "__main__":
    unittest.main()
