"""State fold: Agent entries roll up to their most urgent Agent state, in kitty's order, and how many are in it."""

from __future__ import annotations

import os
import random
import unittest
from typing import Final

from kitty_workspaces.agent_state import AgentEntry, AgentMark, fold, window_entry
from kitty_workspaces_agents import AgentRecord, AgentState

KITTYS_ORDER: Final = ["blocked", "error", "done", "working", "idle"]
"""kitty's order of urgency, most urgent first, in its own words."""


def agent(state: str, window_id: int = 1, *, app: str = "", workspace: str | None = "alpha") -> AgentEntry:
    return window_entry(window_id, AgentRecord(AgentState[state.upper()], None, "", "", app), window_id, workspace)


def agents(*states: str) -> list[AgentEntry]:
    return [agent(state, window_id) for window_id, state in enumerate(states, start=1)]


class FoldTest(unittest.TestCase):
    def test_every_mix_of_states_folds_to_the_most_urgent_and_how_many_are_in_it(self) -> None:
        cases: dict[str, tuple[list[AgentEntry], AgentMark | None]] = {
            "no entry": ([], None),
            "only idle": (agents("idle", "idle"), None),
            "one working": (agents("working"), AgentMark(AgentState.WORKING, 1)),
            "one done": (agents("done"), AgentMark(AgentState.DONE, 1)),
            "one error": (agents("error"), AgentMark(AgentState.ERROR, 1)),
            "one blocked": (agents("blocked"), AgentMark(AgentState.BLOCKED, 1)),
            "working over idle": (agents("idle", "working", "idle"), AgentMark(AgentState.WORKING, 1)),
            "done over working": (agents("working", "done", "done"), AgentMark(AgentState.DONE, 2)),
            "error over done": (agents("done", "error", "done"), AgentMark(AgentState.ERROR, 1)),
            "blocked over every other": (
                agents("done", "done", "done", "blocked", "error", "working", "idle"),
                AgentMark(AgentState.BLOCKED, 1),
            ),
            "two blocked, listed apart": (agents("blocked", "done", "blocked"), AgentMark(AgentState.BLOCKED, 2)),
            "three working": (agents("working", "working", "working"), AgentMark(AgentState.WORKING, 3)),
        }
        for name, (entries, mark) in cases.items():
            with self.subTest(name):
                self.assertEqual(fold(entries), mark)

    def test_kittys_order_is_blocked_error_done_working_idle(self) -> None:
        for more, less in zip(KITTYS_ORDER, KITTYS_ORDER[1:], strict=False):
            with self.subTest(f"{more} over {less}"):
                mark = fold([agent(less, 1), agent(more, 2)])
                self.assertEqual(mark, AgentMark(AgentState[more.upper()], 1) if more != "idle" else None)

    def test_any_reporting_program_counts_whatever_its_app(self) -> None:
        entries = [agent("blocked", 1, app="terraform"), agent("blocked", 2), agent("blocked", 3, app="omp")]
        self.assertEqual(fold(entries), AgentMark(AgentState.BLOCKED, 3))

    def test_where_an_agent_is_does_not_change_the_fold(self) -> None:
        entries = [agent("done", 1, workspace=None), agent("done", 2, workspace="beta")]
        self.assertEqual(fold(entries), AgentMark(AgentState.DONE, 2))


class DifferentialTest(unittest.TestCase):
    """Random entry lists against a plain model: the highest urgency among the states, and how many have it."""

    SEED = int(os.environ.get("AGENT_STATE_SEED", "2026122101"))

    def test_the_fold_does_what_the_plain_model_does(self) -> None:
        rng = random.Random(self.SEED)
        for case in range(500):
            states = [rng.choice(KITTYS_ORDER) for _ in range(rng.randrange(0, 12))]
            with self.subTest(seed=self.SEED, case=case):
                self.assertEqual(
                    fold(agents(*states)),
                    self.model(states),
                    f"seed {self.SEED} (AGENT_STATE_SEED), case {case}: states {states}",
                )

    @staticmethod
    def model(states: list[str]) -> AgentMark | None:
        """kitty's order by position in KITTYS_ORDER; `idle` and nothing fold to no mark."""
        marked = [state for state in states if state != "idle"]
        if not marked:
            return None
        most_urgent = min(marked, key=KITTYS_ORDER.index)
        return AgentMark(AgentState[most_urgent.upper()], marked.count(most_urgent))


if __name__ == "__main__":
    unittest.main()
