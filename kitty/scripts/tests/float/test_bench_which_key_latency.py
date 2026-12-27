"""The latency bench's figures and verdicts (bench_which_key_latency), from runs, trace lines and files given here: no
kitty is started."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from bench_which_key_latency import (
    CHORD_KEY_METRIC,
    FAST_CHORD_BUDGET_MS,
    FAST_CHORD_METRIC,
    FIRST_FRAME_BUDGET_MS,
    FIRST_FRAME_METRIC,
    KEY_HANDLER_BUDGET_MS,
    MAX_FAILED_ROUNDS,
    PRESS_KEY_METRIC,
    WAIT_TO_FRAME_METRIC,
    BenchError,
    Distribution,
    Measured,
    Run,
    budget_lines,
    build_problem,
    distribution,
    measure,
    popup_run,
    rounds_lines,
    summary,
)
from pickers.json_object import JsonObject, parse_json
from which_key_live import WHICH_KEY_BUILD_COMMAND

POPUP_LINE = (
    '{"start_ns":4596587459605,"press":true,"keys":[{"key":"escape","us":501066}],"popup":{"wait_ended_us":100751,'
    '"asked_us":101465,"opened_us":123785,"started_us":123651,"ready_us":123797,"first_frame_us":124398},'
    '"end_us":501876,"end":"cancelled"}'
)
"""A real chord's line: the press, no key, Esc 500 ms after it, from a private kitty showing issue 27's build (issue
28's investigation); kitty pressed at POPUP_PRESSED_S and took POPUP_PRESS_HANDLED_S to dispatch the press."""
POPUP_PRESSED_S = 4596.586754486
POPUP_PRESS_HANDLED_S = 0.0012909499992019846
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
        run = popup_run(POPUP_PRESSED_S, POPUP_PRESS_HANDLED_S, line(POPUP_LINE))

        expected = {
            FIRST_FRAME_METRIC: 125.103119,  # 0.705119 ms from the press to the handler, then 124.398
            WAIT_TO_FRAME_METRIC: 23.647,
            "wait_ended": 101.456119,
            "wait_late_at_least": 0.1651690007980154,  # less 1.29095 ms of the press's dispatch and the 100 ms wait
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
            popup_run(4727.830092872, 0.0008532540005035116, line(UNHEARD_LINE))

    def test_a_line_without_the_popup_is_a_failed_run(self) -> None:
        with self.assertRaisesRegex(BenchError, "the popup never opened"):
            popup_run(81234.567, 0.002, line(UNOPENED_LINE))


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
