"""The latency bench's figures and verdicts (bench_which_key_latency), from runs, trace lines and files given here: no
kitty is started."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from collections.abc import Callable, Sequence
from pathlib import Path

from bench_which_key_latency import (
    CHORD_KEY_METRIC,
    EACH,
    FAST_CHORD_BUDGET_MS,
    FAST_CHORD_METRIC,
    FIRST,
    FIRST_FRAME_BUDGET_MS,
    FIRST_FRAME_METRIC,
    KEY_HANDLER_BUDGET_MS,
    LEAF_KEY_METRIC,
    LEAF_RAN_METRIC,
    MAX_FAILED_ROUNDS,
    PRESS_KEY_METRIC,
    RELOAD,
    SWITCH_ASKED_METRIC,
    SWITCH_KEY_METRIC,
    SWITCH_TO_FRAME_METRIC,
    TREE_NEEDS,
    WAIT_SOURCE,
    WAIT_TO_FRAME_METRIC,
    WARM,
    BenchError,
    Distribution,
    Measured,
    Run,
    TreeProblem,
    against_lines,
    against_tree,
    budget_lines,
    build_problem,
    distribution,
    leaf_lines,
    leaf_run,
    measure,
    popup_run,
    rounds_lines,
    start_lines,
    summary,
    switch_lines,
    switch_run,
)
from pickers.json_object import JsonObject, parse_json
from which_key_live import WHICH_KEY_BUILD_COMMAND

POPUP_LINE = (
    '{"start_ns":4596587459605,"press":true,"keys":[{"key":"escape","us":501066}],"popup":{"wait_ended_us":100751,'
    '"asked_us":101465,"opened_us":123785,"started_us":123651,"ready_us":123797,"first_frame_us":124398},'
    '"end_us":501876,"end":"cancelled"}'
)
"""A real chord's line: the press, no key, Esc 500 ms after it, from a private kitty showing issue 27's build (issue
28's investigation), whose launcher waited POPUP_WAIT_S; kitty pressed at POPUP_PRESSED_S and took
POPUP_PRESS_HANDLED_S to dispatch the press."""
POPUP_WAIT_S = 0.1
POPUP_PRESSED_S = 4596.586754486
POPUP_PRESS_HANDLED_S = 0.0012909499992019846
LEAF_PRESSED_S = POPUP_PRESSED_S + 0.3
"""The leaf's key pressed 300 ms after POPUP_LINE's press, past its first frame (125.103119 ms after that press)."""
UNHEARD_LINE = (
    '{"start_ns":4727830547820,"press":true,"keys":[],"popup":{"wait_ended_us":100589,"asked_us":101146,'
    '"opened_us":113670},"end_us":162394,"end":"failed"}'
)
"""A real chord's line without the binary's stamps: kitty opened the overlay but ran another program in it, so no
report was ever heard (issue 28's investigation, a Target window running `kitten ssh`)."""
UNOPENED_LINE = '{"start_ns":81234567890123,"press":true,"keys":[{"key":"g","us":850}],"end_us":1985,"end":"ran"}'
"""A chord's line with no popup part (leader_chord.trace's example): typed without a pause."""


def line(text: str) -> JsonObject:
    parsed = parse_json(text)
    assert isinstance(parsed, JsonObject)
    return parsed


def launcher_runs(ran: float, press: float, key: float) -> list[Run]:
    """Three launcher runs whose medians are `ran`, `press` and `key`, each with an outlier far above."""
    return [
        {FAST_CHORD_METRIC: ran * scale, PRESS_KEY_METRIC: press * scale, CHORD_KEY_METRIC: key * scale}
        for scale in (0.5, 1.0, 50.0)
    ]


def popup_runs(*frames: float) -> list[Run]:
    """Launcher slow runs, one per wait_to_frame in `frames`, each first frame written 100 ms after its wait."""
    return [{FIRST_FRAME_METRIC: 100.0 + frame, WAIT_TO_FRAME_METRIC: frame} for frame in frames]


def verdicts(lines: list[str], prefix: str) -> list[str]:
    """The verdict ending each line that starts with `prefix`."""
    return [line.rsplit(": ", 1)[1] for line in lines if line.startswith(prefix)]


FIRST_FRAME_PREFIX = "the Which-key popup's first frame"


class BudgetLinesTest(unittest.TestCase):
    def test_the_fast_chord_budget_is_met_by_a_median_at_it_and_missed_just_above(self) -> None:
        cases = ((FAST_CHORD_BUDGET_MS, "met"), (FAST_CHORD_BUDGET_MS + 0.01, "missed"), (2.0, "met"))
        for ran, expected in cases:
            with self.subTest(ran=ran):
                lines = budget_lines({"launcher fast": launcher_runs(ran, 0.5, 0.5)})
                self.assertEqual(verdicts(lines, "fast chord"), [expected])

    def test_the_per_key_budget_is_missed_when_either_chord_key_misses_it(self) -> None:
        above = KEY_HANDLER_BUDGET_MS + 0.01
        cases = (
            ((0.5, 0.5), "met"),
            ((KEY_HANDLER_BUDGET_MS, KEY_HANDLER_BUDGET_MS), "met"),
            ((above, 0.5), "missed"),
            ((0.5, above), "missed"),
            ((5.0, 0.5), "missed"),
        )
        for (press, key), expected in cases:
            with self.subTest(press=press, key=key):
                lines = budget_lines({"launcher fast": launcher_runs(5.0, press, key)})
                self.assertEqual(verdicts(lines, "kitty's main thread per chord key"), [expected])

    def test_the_first_frame_budget_is_met_by_a_median_at_it_and_missed_just_above_with_the_rounds_over(self) -> None:
        cases = (
            ((10.0, FIRST_FRAME_BUDGET_MS, 30.0), "met", "1 of 3 rounds over 16 ms"),
            ((10.0, FIRST_FRAME_BUDGET_MS + 0.01, 30.0), "missed", "2 of 3 rounds over 16 ms"),
        )
        for frames, expected, over in cases:
            with self.subTest(frames=frames):
                (first_frame,) = budget_lines({"launcher slow": popup_runs(*frames)})
                self.assertEqual(verdicts([first_frame], FIRST_FRAME_PREFIX), [expected])
                self.assertIn(over, first_frame)
                self.assertIn(f"median {frames[1]:.2f} ms, p10 ", first_frame)
                self.assertIn(f"min {frames[0]:.2f}, max {frames[2]:.2f}", first_frame)
                self.assertIn(f"the press to the first frame written median {100 + frames[1]:.2f} ms", first_frame)

    def test_only_the_budgets_a_kind_measures_are_printed(self) -> None:
        results: dict[str, list[Run]] = {
            "launcher fast": launcher_runs(5.0, 0.5, 0.5),
            "launcher slow": popup_runs(5.0, 6.0, 7.0),
        }
        lines = budget_lines(results)
        self.assertEqual(len(lines), 3, lines)
        self.assertEqual(verdicts(lines[:1], "fast chord (press to its action running), launcher fast"), ["met"])
        self.assertEqual(
            verdicts(lines[1:2], "kitty's main thread per chord key (the launcher's handler), launcher fast"), ["met"]
        )
        self.assertEqual(
            verdicts(lines[2:], f"{FIRST_FRAME_PREFIX} (the wait ending to the first frame written), launcher slow"),
            ["met"],
        )
        self.assertFalse(any(line.startswith(FIRST_FRAME_PREFIX) and "launcher fast" in line for line in lines), lines)
        self.assertFalse(any(line.startswith("fast chord") and "launcher slow" in line for line in lines), lines)


class PopupRunTest(unittest.TestCase):
    def test_a_line_with_every_stamp_gives_the_press_and_the_wait_to_the_first_frame_and_each_step(self) -> None:
        run = popup_run(POPUP_PRESSED_S, POPUP_PRESS_HANDLED_S, line(POPUP_LINE), POPUP_WAIT_S)

        expected = {
            FIRST_FRAME_METRIC: 125.103119,  # 0.705119 ms from the press to the handler, then 124.398
            WAIT_TO_FRAME_METRIC: 23.647,
            "wait_ended": 101.456119,
            # less 1.29095 ms of the press's dispatch and the 100 ms wait the line's launcher waited
            "wait_late_at_least": 0.1651690007980154,
            "launcher_open": 0.714,
            "kitty_open": 22.32,
            "binary_start": 22.186,
            "ready_wait": 0.146,
            "binary_frame": 0.601,
        }
        self.assertEqual(list(run), list(expected))
        for metric, value in expected.items():
            self.assertAlmostEqual(run[metric], value, places=6, msg=metric)

    def test_a_line_without_the_binarys_stamps_is_a_failed_run_naming_them(self) -> None:
        with self.assertRaisesRegex(
            BenchError, "no first frame on the chord's line, started_us, ready_us, first_frame_us"
        ):
            popup_run(4727.830092872, 0.0008532540005035116, line(UNHEARD_LINE), POPUP_WAIT_S)

    def test_a_line_without_the_popup_is_a_failed_run(self) -> None:
        with self.assertRaisesRegex(BenchError, "the popup never opened"):
            popup_run(81234.567, 0.002, line(UNOPENED_LINE), POPUP_WAIT_S)

    def test_the_wait_late_is_against_the_wait_of_the_launcher_that_wrote_the_line(self) -> None:
        late = popup_run(POPUP_PRESSED_S, POPUP_PRESS_HANDLED_S, line(POPUP_LINE), 0)["wait_late_at_least"]

        self.assertAlmostEqual(late, 100.165169, places=6)


class LeafRunTest(unittest.TestCase):
    def test_a_leaf_pressed_after_the_first_frame_gives_its_key_to_its_action_and_kittys_main_thread_on_it(
        self,
    ) -> None:
        run = leaf_run(LEAF_PRESSED_S, 0.0021, LEAF_PRESSED_S + 0.0015, line(POPUP_LINE))

        self.assertEqual(list(run), [LEAF_RAN_METRIC, LEAF_KEY_METRIC])
        self.assertAlmostEqual(run[LEAF_RAN_METRIC], 1.5, places=6)
        self.assertAlmostEqual(run[LEAF_KEY_METRIC], 2.1, places=6)

    def test_a_leaf_pressed_before_the_first_frame_is_a_failed_run_naming_it(self) -> None:
        before_the_frame = POPUP_PRESSED_S + 0.1
        with self.assertRaisesRegex(BenchError, "the popup's first frame came after the leaf's key was pressed"):
            leaf_run(before_the_frame, 0.002, before_the_frame + 0.001, line(POPUP_LINE))

    def test_a_line_without_the_first_frame_is_a_failed_run(self) -> None:
        for text in (UNHEARD_LINE, UNOPENED_LINE):
            with self.subTest(text=text), self.assertRaisesRegex(BenchError, "the popup never drew its first frame"):
                leaf_run(LEAF_PRESSED_S, 0.002, LEAF_PRESSED_S + 0.001, line(text))


LEAF_LINE = "the leaf pressed with the popup showing"


class LeafLinesTest(unittest.TestCase):
    def test_a_round_counts_inside_the_keys_dispatch_while_its_action_ran_at_most_the_keys_length_after_it(
        self,
    ) -> None:
        runs: list[Run] = [
            {LEAF_RAN_METRIC: 1.0, LEAF_KEY_METRIC: 2.0},
            {LEAF_RAN_METRIC: 2.0, LEAF_KEY_METRIC: 2.0},
            {LEAF_RAN_METRIC: 2.01, LEAF_KEY_METRIC: 2.0},
            {LEAF_RAN_METRIC: 40.0, LEAF_KEY_METRIC: 0.5},
        ]
        (leaf,) = leaf_lines({"launcher leaf": runs, "launcher fast": launcher_runs(5.0, 0.5, 0.5)})

        self.assertTrue(leaf.startswith(f"{LEAF_LINE} (its key to its action running), launcher leaf: "), leaf)
        self.assertIn("median 2.00 ms", leaf)
        self.assertIn("kitty's main thread on its key median 2.00 ms", leaf)
        self.assertTrue(leaf.endswith("its action ran inside the key's own dispatch in 2 of 4 rounds"), leaf)


SWITCH_PRESSED_S = 5021.25
SWITCH_LINE = (
    '{"title":"Window picker","rows":2,"start_ns":5021250400000,"build_us":900,"launcher_us":1600,"spawn_us":2300,'
    '"wait_us":null,"exec_to_frame_us":2610,"first_frame_us":6800,"keys_us":[],"end":"close"}'
)
"""A Window picker's line in the shape crates/picker/src/trace.rs writes, its kitten's handler started 0.4 ms after
the key was pressed at SWITCH_PRESSED_S."""
UNDRAWN_SWITCH_LINE = (
    '{"title":"Window picker","rows":2,"start_ns":5021250400000,"build_us":900,"launcher_us":1600,"spawn_us":2300,'
    '"wait_us":null,"exec_to_frame_us":null,"first_frame_us":null,"keys_us":[],"end":"failed"}'
)
"""The same open, its binary failed before drawing."""


class SwitchRunTest(unittest.TestCase):
    def test_a_line_gives_the_key_to_the_first_frame_and_to_the_overlay_asked_and_kittys_main_thread_on_it(
        self,
    ) -> None:
        run = switch_run(SWITCH_PRESSED_S, 0.0031, line(SWITCH_LINE))

        self.assertEqual(list(run), [SWITCH_TO_FRAME_METRIC, SWITCH_ASKED_METRIC, SWITCH_KEY_METRIC])
        self.assertAlmostEqual(run[SWITCH_TO_FRAME_METRIC], 7.2, places=3)  # 0.4 ms to the handler, then 6.8
        self.assertAlmostEqual(run[SWITCH_ASKED_METRIC], 2.0, places=3)
        self.assertAlmostEqual(run[SWITCH_KEY_METRIC], 3.1, places=6)

    def test_a_line_without_the_first_frame_is_a_failed_run(self) -> None:
        with self.assertRaisesRegex(BenchError, "the new Picker never drew its first frame"):
            switch_run(SWITCH_PRESSED_S, 0.0031, line(UNDRAWN_SWITCH_LINE))


class SwitchLinesTest(unittest.TestCase):
    def test_a_round_counts_inside_the_keys_dispatch_while_the_overlay_was_asked_for_at_most_its_length_after_it(
        self,
    ) -> None:
        runs: list[Run] = [
            {SWITCH_TO_FRAME_METRIC: 7.0, SWITCH_ASKED_METRIC: 2.0, SWITCH_KEY_METRIC: 3.0},
            {SWITCH_TO_FRAME_METRIC: 8.0, SWITCH_ASKED_METRIC: 3.0, SWITCH_KEY_METRIC: 3.0},
            {SWITCH_TO_FRAME_METRIC: 40.0, SWITCH_ASKED_METRIC: 35.0, SWITCH_KEY_METRIC: 0.5},
        ]
        (switch,) = switch_lines({"c59dbcb switch": runs, "c59dbcb fast": launcher_runs(5.0, 0.5, 0.5)})

        self.assertTrue(
            switch.startswith(
                "a Picker's key pressed in another Picker (its key to the new Picker's first frame written), "
                "c59dbcb switch: median 8.00 ms"
            ),
            switch,
        )
        self.assertIn("kitty's main thread on its key median 3.00 ms", switch)
        self.assertTrue(
            switch.endswith("the new Picker's overlay was asked for inside the key's own dispatch in 2 of 3 rounds"),
            switch,
        )


def fast_runs(*ran: float) -> list[Run]:
    return [{FAST_CHORD_METRIC: value} for value in ran]


class AgainstLinesTest(unittest.TestCase):
    """The old tree's fast chords 1 to 10 ms: its spread p10 1.1, median 5.5, p90 9.9."""

    OLD = fast_runs(*(float(value) for value in range(1, 11)))

    def test_this_trees_median_at_the_old_p90_is_within_the_old_spread_and_one_just_above_it_outside(self) -> None:
        for median, expected in ((9.9, "within"), (9.91, "outside"), (0.5, "within")):
            with self.subTest(median=median):
                (fast,) = against_lines(
                    {"launcher fast": fast_runs(median), "617a19e fast": self.OLD}, "launcher", "617a19e"
                )
                self.assertTrue(fast.endswith(f": {expected} the 617a19e spread"), fast)
                self.assertIn("617a19e median 5.50 ms (p10 1.10, p90 9.90)", fast)

    def test_each_figure_both_trees_measured_is_compared_and_no_other(self) -> None:
        results: dict[str, list[Run]] = {
            "launcher slow": popup_runs(5.0, 6.0, 7.0),
            "617a19e slow": popup_runs(105.0, 106.0, 107.0),
            "launcher leaf": [{LEAF_RAN_METRIC: 1.0, LEAF_KEY_METRIC: 2.0}],
            "launcher fast": fast_runs(2.0),
            "launcher switch": [{SWITCH_TO_FRAME_METRIC: 7.0}],
            "617a19e switch": [{SWITCH_TO_FRAME_METRIC: 40.0}],
        }
        (slow, switch) = against_lines(results, "launcher", "617a19e")

        self.assertTrue(slow.startswith("the press to the popup's first frame written, launcher against 617a19e"))
        self.assertIn("launcher median 106.00 ms", slow)
        self.assertIn("617a19e median 206.00 ms", slow)
        self.assertTrue(switch.startswith("a Picker's key pressed in another Picker"), switch)
        self.assertTrue(switch.endswith(": within the 617a19e spread"), switch)


class AgainstTreeTest(unittest.TestCase):
    def tree(self, root: Path, wait: str) -> None:
        """A tree at `root` with the files the bench needs, its popup_wait.py assigning WAIT_S `wait`."""
        for name in TREE_NEEDS:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("")
        (root / WAIT_SOURCE).write_text(f"from typing import Final\n\nWAIT_S: Final = {wait}\n")

    def test_a_tree_is_labelled_with_its_directorys_name_and_has_its_launchers_wait(self) -> None:
        with tempfile.TemporaryDirectory() as made:
            root = Path(made) / "617a19e"
            self.tree(root, "0.1")

            tree = against_tree(root)

        self.assertEqual((tree.label, tree.root, tree.wait_s), ("617a19e", root, 0.1))

    def test_a_tree_without_a_number_for_its_wait_or_without_the_launcher_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as made:
            root = Path(made) / "old"
            self.tree(root, "WAIT")
            with self.assertRaisesRegex(TreeProblem, "assigns WAIT_S no number"):
                against_tree(root)
            (root / "scripts/leader_chord/launcher.py").unlink()
            with self.assertRaisesRegex(TreeProblem, "has no scripts/leader_chord/launcher.py"):
                against_tree(root)


class StatisticsTest(unittest.TestCase):
    def test_the_distribution_of_ten_values(self) -> None:
        values = [float(value) for value in (7, 3, 10, 1, 5, 9, 2, 8, 4, 6)]
        self.assertEqual(distribution(values), Distribution(5.5, 1.1, 9.9, 1.0, 10.0, 10))

    def test_one_value_is_every_figure(self) -> None:
        self.assertEqual(distribution([4.25]), Distribution(4.25, 4.25, 4.25, 4.25, 4.25, 1))

    def test_a_metric_counts_only_the_runs_that_have_it(self) -> None:
        runs: list[Run] = [{"a": 10.0, "b": 2.0}, *({"a": float(value)} for value in range(1, 10))]
        rows = summary("kind", runs)
        self.assertEqual(
            rows,
            [
                "| kind | a | 5.50 | 1.10 | 9.90 | 1.00 | 10.00 | 10 |",
                "| kind | b | 2.00 | 2.00 | 2.00 | 2.00 | 2.00 | 1 |",
            ],
        )


def start_run(first: float, warm: Sequence[float], reload: float) -> Run:
    """One kitty start's run: its first chord `first` ms, its warm chords `warm`, its chord after a config reload
    `reload`, each press a tenth of its chord."""
    measures = [(FIRST, first), *((WARM, ran) for ran in warm), (RELOAD, reload)]
    run: Run = {}
    for number, (step, ran) in enumerate(measures):
        each = f"{EACH}{number}" if step == WARM else ""
        run[f"{step} {FAST_CHORD_METRIC}{each}"] = ran
        run[f"{step} {PRESS_KEY_METRIC}{each}"] = ran / 10
    return run


START_LINE = "first press after kitty starts"
RELOAD_LINE = "first press after a config reload"


class StartLinesTest(unittest.TestCase):
    """Two kitty starts of one kind, their warm chords 1 to 10 ms between them: the warm spread p10 1.1, p90 9.9."""

    def runs(self, first: float) -> list[Run]:
        return [start_run(first, (1.0, 2.0, 3.0, 4.0, 5.0), 20.0), start_run(first, (6.0, 7.0, 8.0, 9.0, 10.0), 30.0)]

    def test_a_first_press_at_the_warm_p90_is_within_the_warm_spread_and_one_just_above_it_outside(self) -> None:
        for first, expected in ((9.9, "within the warm spread"), (9.91, "outside the warm spread"), (0.5, "within")):
            with self.subTest(first=first):
                lines = start_lines({"with the warm-up": self.runs(first)})
                self.assertTrue(verdicts(lines, START_LINE)[0].startswith(expected), lines)

    def test_the_warm_spread_pools_every_warm_chord_of_every_start_and_the_reload_line_takes_their_median(self) -> None:
        start, reload = start_lines({"without the warm-up": self.runs(70.0)})

        self.assertIn("without the warm-up: median 70.00 ms (n=2), kitty's main thread on the press median 7.00", start)
        self.assertIn("the warm press p10 1.10, median 5.50, p90 9.90 ms (n=10): outside", start)
        self.assertTrue(reload.startswith(RELOAD_LINE), reload)
        self.assertIn("median 25.00 ms (n=2), kitty's main thread on the press median 2.50 ms", reload)

    def test_the_table_pools_a_metric_measured_several_times_per_run(self) -> None:
        rows = summary("kind", self.runs(70.0))

        self.assertIn(f"| kind | {WARM} {FAST_CHORD_METRIC} | 5.50 | 1.10 | 9.90 | 1.00 | 10.00 | 10 |", rows)
        self.assertEqual(len(rows), 6, rows)

    def test_a_kind_with_no_runs_says_nothing(self) -> None:
        self.assertEqual(start_lines({"with the warm-up": []}), [])


class MeasureTest(unittest.TestCase):
    KINDS = ("a fast", "a slow", "b fast", "b slow", "launcher fast", "launcher slow")
    ROUNDS = 12

    def measured(
        self,
        fails: Callable[[str, int], bool] = lambda _kind, _nth: False,
        error: Callable[[str], Exception] = lambda name: BenchError(f"{name} failed on purpose"),
    ) -> tuple[list[str], Measured]:
        """The kinds in the order measure ran them, and what it measured, each run numbered in that order; a kind's
        `nth` call (1 its cold run) for which `fails(kind, nth)` holds raises `error(kind)`."""
        calls: list[str] = []

        def kind(name: str) -> Callable[[], Run]:
            def run() -> Run:
                calls.append(name)
                if fails(name, calls.count(name)):
                    raise error(name)
                return {"call": float(len(calls))}

            return run

        with contextlib.redirect_stderr(io.StringIO()):
            measured = measure({name: kind(name) for name in self.KINDS}, self.ROUNDS)
        return calls, measured

    def test_each_kind_runs_once_cold_and_discarded_then_once_per_round_in_a_shuffled_order(self) -> None:
        calls, measured = self.measured()
        results = measured.results

        cold, rounds = calls[: len(self.KINDS)], calls[len(self.KINDS) :]
        self.assertEqual(sorted(cold), sorted(self.KINDS))
        orders = [tuple(rounds[at : at + len(self.KINDS)]) for at in range(0, len(rounds), len(self.KINDS))]
        self.assertEqual(len(orders), self.ROUNDS)
        for order in orders:
            self.assertEqual(sorted(order), sorted(self.KINDS))
        self.assertGreater(len(set(orders)), 1, "every round in the same order")
        first_kinds = {order[0] for order in orders}
        self.assertGreater(len(first_kinds), 1, "one kind always first")
        for name, runs in results.items():
            self.assertEqual(len(runs), self.ROUNDS, name)
            self.assertTrue(all(run["call"] > len(self.KINDS) for run in runs), "a cold run kept")

    def test_the_order_is_the_same_on_every_run(self) -> None:
        self.assertEqual(self.measured()[0], self.measured()[0])

    def test_a_round_whose_run_fails_every_attempt_is_discarded_whole_named_and_made_up(self) -> None:
        calls, measured = self.measured(lambda kind, nth: kind == "launcher slow" and nth == 4)  # in round 3

        kinds = len(self.KINDS)
        round_3_starts = kinds + 2 * kinds + 1  # the cold runs, then two rounds
        failed_at = calls.index("launcher slow", round_3_starts - 1) + 1
        self.assertEqual(measured.failed_rounds, ["round 3: launcher slow: launcher slow failed on purpose"])
        self.assertIsNone(measured.stopped)
        for name, runs in measured.results.items():
            self.assertEqual(len(runs), self.ROUNDS, name)
            self.assertFalse(any(round_3_starts <= run["call"] <= failed_at for run in runs), f"{name} kept round 3")

    def test_more_failed_rounds_than_the_bound_stop_with_the_rounds_done(self) -> None:
        _, measured = self.measured(lambda kind, nth: kind == "a slow" and nth >= 4)  # from round 3 on

        self.assertEqual({len(runs) for runs in measured.results.values()}, {2})
        self.assertEqual(len(measured.failed_rounds), MAX_FAILED_ROUNDS + 1)
        self.assertEqual(measured.stopped, f"more than {MAX_FAILED_ROUNDS} rounds failed")

    def test_a_stalled_kitty_in_a_round_stops_with_the_rounds_done_and_why(self) -> None:
        # A remote-control call to a kitty stopped for over 2 s times out (kitty_remote.client).
        _, measured = self.measured(
            lambda kind, nth: kind == "launcher fast" and nth == 4, lambda _: TimeoutError("timed out")
        )

        self.assertEqual({len(runs) for runs in measured.results.values()}, {2})
        self.assertEqual(measured.stopped, "round 3: timed out")

    def test_a_kitty_gone_before_the_cold_run_ends_stops_with_no_rounds_and_why(self) -> None:
        _, measured = self.measured(
            lambda kind, _nth: kind == "launcher slow", lambda _: ConnectionRefusedError("refused")
        )

        self.assertEqual(measured.done, 0)
        self.assertEqual(measured.stopped, "the cold run: refused")

    def test_an_incomplete_session_says_so_with_its_rounds_and_reason(self) -> None:
        runs: list[Run] = [{"call": 1.0}, {"call": 2.0}]
        measured = Measured(dict.fromkeys(self.KINDS, runs), ["round 3: a slow: lost"] * 4, "more than 3 rounds failed")

        lines = rounds_lines(30, measured)

        self.assertIn("rounds: 2 of 30, order seed", lines[0])
        self.assertIn("  round 3: a slow: lost", lines)
        self.assertEqual(lines[-1], "INCOMPLETE: stopped after 2 of 30 rounds: more than 3 rounds failed")


class BuildProblemTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.build = self.dir / "kitty-which-key"
        self.source = self.dir / "a source.rs"
        self.source.write_text("")
        self.build.write_text("")
        (self.dir / "kitty-which-key.d").write_text(f"{self.build}: {self.dir / 'lib.rs'} {self.dir}/a\\ source.rs\n")
        (self.dir / "lib.rs").write_text("")
        for path, mtime in ((self.dir / "lib.rs", 1000), (self.source, 1000), (self.build, 2000)):
            os.utime(path, (mtime, mtime))

    def test_a_build_newer_than_every_source_it_lists_is_benched(self) -> None:
        self.assertIsNone(build_problem(self.build))

    def test_a_build_older_than_a_source_names_it_and_the_build_command(self) -> None:
        os.utime(self.source, (3000, 3000))
        problem = build_problem(self.build)
        assert problem is not None
        self.assertIn(f"older than {self.source}", problem)
        self.assertIn(WHICH_KEY_BUILD_COMMAND, problem)

    def test_a_source_it_lists_that_is_gone_is_stale_naming_it_and_the_build_command(self) -> None:
        self.source.unlink()
        problem = build_problem(self.build)
        assert problem is not None
        self.assertIn(f"built from {self.source}, which cannot be read", problem)
        self.assertIn(WHICH_KEY_BUILD_COMMAND, problem)

    def test_no_build_names_the_build_command(self) -> None:
        self.build.unlink()
        problem = build_problem(self.build)
        assert problem is not None
        self.assertIn(WHICH_KEY_BUILD_COMMAND, problem)


if __name__ == "__main__":
    unittest.main()
