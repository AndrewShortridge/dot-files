"""Frecency: the decay (held to scripts/tests/frecency's fixtures), a run's bump, ranks, the frecent-first order and the usage store."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Final, NoReturn
from unittest import mock

from picker_fakes import NOW
from pickers.frecency import Use, bump, forget, frecent_first, load, ranks, record, save, score
from pickers.json_object import JsonObject, parse_json

HOUR: Final = 3600.0
DAY: Final = 24 * HOUR
WEEK: Final = 7 * DAY
DECAY_FIXTURES: Final = Path(__file__).parents[1] / "frecency" / "fixtures"
"""The decay's fixtures: `<stem>.entries.json` of keys to count and last_used_ms, `<stem>.now` in ms,
`<stem>.expected.txt` of `key<TAB>score` lines."""


def decay_case(stem: str) -> tuple[dict[str, float], dict[str, float]]:
    """The scores `score` gives fixture `stem`'s entries at its now, and the scores the fixture expects."""
    now = int((DECAY_FIXTURES / f"{stem}.now").read_text(encoding="utf-8")) / 1000
    entries = parse_json((DECAY_FIXTURES / f"{stem}.entries.json").read_text(encoding="utf-8"))
    assert isinstance(entries, JsonObject)
    scores: dict[str, float] = {}
    for key, entry in entries.items():
        assert isinstance(entry, JsonObject)
        count, last_used_ms = entry["count"], entry["last_used_ms"]
        assert isinstance(count, int) and isinstance(last_used_ms, int)
        scores[key] = score(Use(count, last_used_ms / 1000), now)
    lines = (DECAY_FIXTURES / f"{stem}.expected.txt").read_text(encoding="utf-8").splitlines()
    expected = {key: float(value) for key, value in (line.split("\t") for line in lines if line)}
    return scores, expected


class ScoreTest(unittest.TestCase):
    def test_a_use_weighs_as_the_fixtures_say(self) -> None:
        """4 within the hour, 2 the day, 0.5 the week and 0.25 after, each bucket's edges included. Compared by key:
        the fixtures list ties by key, `ranks` orders them by last run, then key."""
        stems = sorted(path.name.removesuffix(".entries.json") for path in DECAY_FIXTURES.glob("*.entries.json"))
        self.assertTrue(stems, f"no fixtures in {DECAY_FIXTURES}")
        for stem in stems:
            with self.subTest(fixture=stem):
                scores, expected = decay_case(stem)
                self.assertEqual(scores, expected)


class BumpTest(unittest.TestCase):
    def test_a_first_run_counts_one_at_now(self) -> None:
        self.assertEqual(bump({}, "new_tab", NOW), {"new_tab": Use(1, NOW)})

    def test_a_run_again_counts_one_more_at_now_and_leaves_the_rest(self) -> None:
        usage = {"new_tab": Use(4, NOW - DAY), "close_window": Use(1, NOW - HOUR)}
        self.assertEqual(
            bump(usage, "new_tab", NOW),
            {"new_tab": Use(5, NOW), "close_window": Use(1, NOW - HOUR)},
        )
        self.assertEqual(usage["new_tab"], Use(4, NOW - DAY), "the usage given is not changed")


class RanksTest(unittest.TestCase):
    def test_the_most_frecent_ranks_highest_and_ties_go_to_the_one_run_last(self) -> None:
        usage = {
            "often_long_ago": Use(10, NOW - 2 * WEEK),  # 2.5
            "once_just_now": Use(1, NOW),  # 4
            "twice_today": Use(2, NOW - 2 * HOUR),  # 4, run before once_just_now
            "rarely": Use(1, NOW - 2 * DAY),  # 0.5
        }
        self.assertEqual(
            ranks(usage, NOW),
            {"rarely": 1, "often_long_ago": 2, "twice_today": 3, "once_just_now": 4},
        )

    def test_no_usage_no_ranks(self) -> None:
        self.assertEqual(ranks({}, NOW), {})


class FrecentFirstTest(unittest.TestCase):
    def test_the_top_ranked_move_to_the_front_highest_first_and_the_rest_keep_their_order(self) -> None:
        item_ranks = {"a": 0, "b": 3, "c": 0, "d": 1, "e": 2}
        self.assertEqual(frecent_first(list(item_ranks), item_ranks.__getitem__, 2), ["b", "e", "a", "c", "d"])


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.dir / "picker-usage" / "commands.json"

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(text, encoding="utf-8")

    def test_saved_usage_loads_back_in_a_new_directory(self) -> None:
        usage = {"new_tab": Use(2, NOW), "kitten /x.py ✓": Use(1, NOW - DAY)}
        save(self.path, usage)
        self.assertEqual(load(self.path), usage)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600, "only this user reads what was run")

    def test_a_missing_store_is_no_usage(self) -> None:
        self.assertEqual(load(self.path), {})

    def test_a_store_that_is_not_one_of_this_version_is_no_usage(self) -> None:
        for text in ("", "{", "\xff", "[]", '{"version":2,"uses":{}}', '{"version":1,"uses":[]}', '{"uses":{}}'):
            with self.subTest(text=text):
                self.write(text)
                self.assertEqual(load(self.path), {})

    def test_entries_that_are_not_a_positive_count_and_a_time_are_left_out(self) -> None:
        uses: dict[str, object] = {
            "good": {"count": 2, "last_used": 5},
            "zero": {"count": 0, "last_used": 5},
            "boolean": {"count": True, "last_used": 5},
            "fractional": {"count": 1.5, "last_used": 5},
            "no_time": {"count": 1},
            "text_time": {"count": 1, "last_used": "now"},
            "infinite": {"count": 1, "last_used": float("inf")},
            "not_an_entry": 3,
        }
        self.write(json.dumps({"version": 1, "uses": uses}))
        self.assertEqual(load(self.path), {"good": Use(2, 5.0)})

    def test_a_run_is_recorded_and_a_corrupt_store_written_anew(self) -> None:
        self.write("not json")
        record(self.path, "new_tab", NOW)
        record(self.path, "new_tab", NOW + 1)
        self.assertEqual(load(self.path), {"new_tab": Use(2, NOW + 1)})

    def test_a_failed_write_or_rename_leaves_the_old_store_whole_and_no_temporary_file(self) -> None:
        def disk_full(descriptor: int, *_args: object, **_kwargs: object) -> NoReturn:
            os.close(descriptor)
            raise OSError("disk full")

        save(self.path, {"new_tab": Use(1, NOW)})
        before = self.path.read_bytes()
        failures = {
            "write": mock.patch("pickers.files.os.fdopen", side_effect=disk_full),
            "rename": mock.patch("pickers.frecency.os.replace", side_effect=OSError("disk full")),
        }
        for step, failure in failures.items():
            with self.subTest(failing=step):
                with failure, self.assertRaises(OSError):
                    save(self.path, {"new_tab": Use(2, NOW)})
                self.assertEqual(self.path.read_bytes(), before)
                self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_an_unwritable_directory_raises(self) -> None:
        self.path.parent.mkdir()
        self.path.parent.chmod(stat.S_IRUSR | stat.S_IXUSR)
        self.addCleanup(self.path.parent.chmod, stat.S_IRWXU)
        with self.assertRaises(PermissionError):
            record(self.path, "new_tab", NOW)

    def test_forgetting_a_key_drops_its_use_and_keeps_the_others(self) -> None:
        save(self.path, {"saved": Use(3, NOW), "tool": Use(1, NOW - DAY)})
        forget(self.path, "saved")
        self.assertEqual(load(self.path), {"tool": Use(1, NOW - DAY)})

    def test_forgetting_a_key_never_used_writes_nothing(self) -> None:
        forget(self.path, "saved")
        self.assertFalse(self.path.parent.exists(), "no store made")


if __name__ == "__main__":
    unittest.main()
