"""Repo status store: one entry per shown git directory, re-read on a touch, dirty checked without waiting, its version
moving only on a change."""

from __future__ import annotations

import os
import random
import unittest
from dataclasses import dataclass, replace
from typing import Final

from kitty_workspaces.fakes import FakeClock
from kitty_workspaces.repo_files import OsRepoFiles
from kitty_workspaces.repo_status import Dirty, RepoStatus
from kitty_workspaces.repo_status_store import CHECK_POLL_S, RepoStatusStore
from kitty_workspaces.snapshot_fakes import FakeCheck, FakeRepoFiles, FakeSpawner
from repo_fixtures import git, new_repo, temp_dir


class RepoStatusStoreTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = temp_dir(self)
        self.repo = new_repo(scratch / "repo")
        self.other = new_repo(scratch / "other", branch="trunk")
        self.git_dir, self.other_git_dir = str(self.repo / ".git"), str(self.other / ".git")
        self.store = RepoStatusStore(OsRepoFiles(), None)

    def test_retain_reads_each_new_entry_and_touch_rereads_it_bumping_the_version_only_on_a_change(self) -> None:
        self.store.retain({self.git_dir: str(self.repo)}, 0.0)
        self.assertEqual(self.store.status(self.git_dir), RepoStatus("main"))
        version = self.store.version

        self.store.touch(self.git_dir, 0.0)
        self.assertEqual(self.store.version, version, "nothing changed")

        git(self.repo, "switch", "-q", "-c", "other")
        self.assertEqual(self.store.status(self.git_dir), RepoStatus("main"), "read only on a touch")
        self.store.touch(self.git_dir, 0.0)
        self.assertEqual(self.store.status(self.git_dir), RepoStatus("other"))
        self.assertGreater(self.store.version, version)

    def test_a_touch_of_a_git_directory_no_row_shows_reads_nothing(self) -> None:
        self.store.retain({self.git_dir: str(self.repo)}, 0.0)
        version = self.store.version
        self.store.touch(self.other_git_dir, 0.0)
        self.assertIsNone(self.store.status(self.other_git_dir))
        self.assertEqual(self.store.version, version)

    def test_retain_drops_the_entries_no_row_uses(self) -> None:
        self.store.retain({self.git_dir: str(self.repo), self.other_git_dir: str(self.other)}, 0.0)
        self.assertEqual(self.store.status(self.other_git_dir), RepoStatus("trunk"))
        version = self.store.version

        self.store.retain({self.git_dir: str(self.repo)}, 0.0)

        self.assertIsNone(self.store.status(self.other_git_dir))
        self.assertEqual(self.store.status(self.git_dir), RepoStatus("main"))
        self.assertGreater(self.store.version, version)
        version = self.store.version
        self.store.retain({self.git_dir: str(self.repo)}, 0.0)
        self.assertEqual(self.store.version, version, "the same entries again")

    def test_without_a_spawner_nothing_is_checked(self) -> None:
        self.store.retain({self.git_dir: str(self.repo)}, 0.0)
        self.store.touch(self.git_dir, 0.0)
        self.assertIsNone(self.store.next_tick_s())
        self.assertEqual(self.store.status(self.git_dir), RepoStatus("main"))


A, B, C = "/a/.git", "/b/.git", "/c/.git"
PLACES: Final = {A: "/a", B: "/b", C: "/c"}
MAIN: Final = b"ref: refs/heads/main\n"
TOPIC: Final = b"ref: refs/heads/topic\n"


class DirtyCheckTest(unittest.TestCase):
    """The dirty check through a fake spawner, whose checks run until the test finishes them, and a fake clock."""

    def setUp(self) -> None:
        self.files = FakeRepoFiles({A: MAIN, B: TOPIC})
        self.spawner = FakeSpawner()
        self.clock = FakeClock()
        self.store = RepoStatusStore(self.files, self.spawner)

    def retain(self, *git_dirs: str) -> None:
        self.store.retain({git_dir: PLACES[git_dir] for git_dir in git_dirs}, self.clock())

    def tick(self) -> bool:
        """One tick, then more while a check is due, as kitty's main loop runs them; whether a Repo status changed."""
        changed = self.store.tick(self.clock())
        while self.store.next_tick_s() == 0.0:
            changed = self.store.tick(self.clock()) or changed
        return changed

    def only_check(self) -> FakeCheck:
        (check,) = self.spawner.running()
        return check

    def test_a_clean_and_a_dirty_result_show_once_a_tick_collects_them(self) -> None:
        self.retain(A, B)
        self.assertEqual(self.store.status(A), RepoStatus("main"), "not yet checked")
        self.assertEqual(self.store.next_tick_s(), 0.0)
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a", "/b"])
        self.assertEqual(self.store.next_tick_s(), CHECK_POLL_S)
        self.assertFalse(self.store.tick(self.clock()), "both still run")

        a_check, b_check = self.spawner.started
        a_check.finish(Dirty.CLEAN)
        b_check.finish(Dirty.DIRTY)
        self.assertEqual(self.store.status(A), RepoStatus("main"), "collected only by a tick")
        self.assertTrue(self.tick())

        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.CLEAN))
        self.assertEqual(self.store.status(B), RepoStatus("topic", dirty=Dirty.DIRTY))
        self.assertTrue(a_check.closed and b_check.closed)
        self.assertIsNone(self.store.next_tick_s(), "nothing runs or is due")

    def test_a_tick_starts_one_check_and_asks_for_the_next_tick_at_once(self) -> None:
        self.retain(A, B)
        self.store.tick(self.clock())
        self.assertEqual(self.spawner.work_trees(), ["/a"])
        self.assertEqual(self.store.next_tick_s(), 0.0)
        self.store.tick(self.clock())
        self.assertEqual(self.spawner.work_trees(), ["/a", "/b"])

    def test_touches_during_a_check_give_exactly_one_rerun_after_it(self) -> None:
        self.retain(A)
        self.tick()
        for _ in range(3):
            self.store.touch(A, self.clock())
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a"], "one check per repository at a time")

        self.only_check().finish(Dirty.DIRTY)
        self.assertTrue(self.tick())
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.DIRTY))
        self.assertEqual(self.spawner.work_trees(), ["/a", "/a"], "the rerun starts as the first ends")

        self.only_check().finish(Dirty.CLEAN)
        self.tick()
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.CLEAN))
        self.assertEqual(len(self.spawner.started), 2, "one rerun, however many touches")
        self.assertIsNone(self.store.next_tick_s())

    def test_two_touches_before_a_tick_start_one_check(self) -> None:
        self.retain(A)
        self.store.touch(A, self.clock())
        self.store.touch(A, self.clock())
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a"])

    def test_retain_without_an_entry_kills_its_check_and_drops_its_result(self) -> None:
        self.retain(A, B)
        self.tick()
        a_check = self.spawner.started[0]

        self.retain(B)
        self.assertTrue(a_check.closed)
        version = self.store.version
        a_check.finish(Dirty.DIRTY)
        self.assertFalse(self.tick())
        self.assertEqual(self.store.version, version)
        self.assertIsNone(self.store.status(A))

        self.retain(A, B)
        self.assertEqual(self.store.status(A), RepoStatus("main"), "a new entry, not yet checked")
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a", "/b", "/a"])

    def test_an_identical_result_bumps_no_version(self) -> None:
        self.retain(A)
        self.tick()
        self.only_check().finish(Dirty.CLEAN)
        self.assertTrue(self.tick())
        version = self.store.version

        self.store.touch(A, self.clock())
        self.assertEqual(self.store.version, version, "a touch keeps the last result")
        self.tick()
        self.only_check().finish(Dirty.CLEAN)
        self.assertFalse(self.tick())
        self.assertEqual(self.store.version, version)

    def test_a_touch_lays_the_last_result_over_the_facts_it_rereads(self) -> None:
        self.retain(A)
        self.tick()
        self.only_check().finish(Dirty.DIRTY)
        self.tick()
        self.files.heads[A] = TOPIC
        self.store.touch(A, self.clock())
        self.assertEqual(self.store.status(A), RepoStatus("topic", dirty=Dirty.DIRTY))

    def test_close_kills_every_running_check(self) -> None:
        self.retain(A, B)
        self.tick()
        self.store.close()
        self.assertEqual(self.spawner.running(), [])
        self.assertIsNone(self.store.next_tick_s())

    def test_an_entry_whose_files_tell_nothing_is_never_checked(self) -> None:
        self.retain(C)
        self.store.touch(C, self.clock())
        self.assertIsNone(self.store.status(C))
        self.assertIsNone(self.store.next_tick_s())

    def test_a_check_that_cannot_start_gives_unknown_never_clean_and_no_back_off(self) -> None:
        self.spawner.fails = True
        self.retain(A)
        self.assertTrue(self.tick())
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.assertIsNone(self.store.next_tick_s())
        self.store.touch(A, self.clock())
        self.assertEqual(self.store.next_tick_s(), 0.0, "the next touch tries again")

    def test_a_non_zero_exit_gives_unknown_and_no_back_off(self) -> None:
        self.retain(A)
        self.tick()
        self.only_check().finish(Dirty.UNKNOWN)
        self.assertTrue(self.tick())
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.store.touch(A, self.clock())
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a", "/a"])

    def timed_out(self) -> FakeCheck:
        """A's first check, started at 0 s and timed out by a tick at 2 s: the time the 2-second limit ends."""
        self.retain(A)
        self.tick()
        check = self.only_check()
        self.clock.now = 2.0
        self.assertTrue(self.tick())
        return check

    def assertRestsUntil32(self, store: RepoStatusStore) -> None:
        """A, timed out at 2 s: in `store` a touch just before 32 s arms no tick, and one at 32 s does."""
        store.touch(A, 31.999)
        self.assertIsNone(store.next_tick_s(), "a touch in the rest")
        store.touch(A, 32.0)
        self.assertEqual(store.next_tick_s(), 0.0, "the first touch after the rest")

    def test_a_check_still_running_after_2_seconds_is_killed_and_gives_unknown(self) -> None:
        self.retain(A)
        self.tick()
        check = self.only_check()
        self.clock.now = 1.99
        self.assertFalse(self.tick())
        self.assertFalse(check.closed)
        self.assertEqual(self.store.status(A), RepoStatus("main"), "no `?` before a result")
        self.assertEqual(self.store.next_tick_s(), CHECK_POLL_S)

        self.clock.now = 2.0
        self.assertTrue(self.tick())
        self.assertTrue(check.closed, "killed")
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN), "the branch stays")
        self.assertIsNone(self.store.next_tick_s(), "nothing runs or is due")

    def test_after_a_timeout_no_touch_checks_for_30_seconds_and_the_first_after_does(self) -> None:
        self.timed_out()
        for now in (2.5, 10.0, 31.9):
            self.clock.now = now
            self.store.touch(A, now)
            self.assertIsNone(self.store.next_tick_s(), f"no tick armed at {now} s")
            self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a"])

        self.files.heads[A] = TOPIC
        self.store.touch(A, 31.9)
        self.assertEqual(self.store.status(A), RepoStatus("topic", dirty=Dirty.UNKNOWN), "file facts still read")

        self.clock.now = 40.0
        self.assertIsNone(self.store.next_tick_s(), "the back-off ending starts nothing")
        self.store.touch(A, 40.0)
        self.assertEqual(self.store.next_tick_s(), 0.0)
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a", "/a"])

        second = self.only_check()
        self.clock.now = 41.9
        self.tick()
        self.assertFalse(second.closed, "the limit counts from this check's start")
        self.clock.now = 42.0
        self.tick()
        self.assertTrue(second.closed)
        self.assertIsNone(self.store.next_tick_s(), "resting again")

    def test_the_back_off_ends_exactly_30_seconds_after_the_timeout(self) -> None:
        self.timed_out()
        self.assertRestsUntil32(self.store)

    def test_a_rerun_queued_during_a_check_that_times_out_is_dropped(self) -> None:
        self.retain(A)
        self.tick()
        self.store.touch(A, 1.0)
        self.clock.now = 2.0
        self.tick()
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.assertIsNone(self.store.next_tick_s())
        self.assertEqual(self.spawner.work_trees(), ["/a"])

    def test_a_result_collected_after_the_limit_counts_and_starts_no_back_off(self) -> None:
        self.retain(A)
        self.tick()
        self.clock.now = 1.9
        self.only_check().finish(Dirty.CLEAN)
        self.clock.now = 2.5
        self.assertTrue(self.tick())
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.CLEAN))
        self.store.touch(A, 2.6)
        self.assertEqual(self.store.next_tick_s(), 0.0)

    def test_another_repository_is_checked_while_one_rests(self) -> None:
        self.timed_out()
        self.retain(A, B)
        self.tick()
        self.store.touch(A, 3.0)
        self.store.touch(B, 3.0)
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a", "/b"])
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN))

    def test_a_repository_dropped_while_it_rests_and_added_again_still_rests(self) -> None:
        self.timed_out()
        self.clock.now = 3.0
        self.retain()
        self.clock.now = 10.0
        self.retain(A)
        self.assertEqual(self.store.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN), "`?` at once, not `main`")
        self.assertIsNone(self.store.next_tick_s(), "no check due")
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a"])
        self.assertRestsUntil32(self.store)

    def test_a_rest_that_ends_while_its_repository_is_dropped_is_forgotten(self) -> None:
        self.timed_out()
        self.clock.now = 3.0
        self.retain()
        self.clock.now = 32.0
        self.retain(A)
        self.assertEqual(self.store.status(A), RepoStatus("main"), "new, not yet checked")
        self.assertEqual(self.store.next_tick_s(), 0.0)
        self.tick()
        self.assertEqual(self.spawner.work_trees(), ["/a", "/a"])

    def test_a_new_store_takes_over_the_rests_of_the_one_before(self) -> None:
        self.timed_out()
        self.store.close()
        later = RepoStatusStore(self.files, self.spawner, self.store.rests(3.0))
        later.retain({A: "/a"}, 10.0)
        self.assertEqual(later.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.assertIsNone(later.next_tick_s())
        self.assertRestsUntil32(later)

        self.assertEqual(self.store.rests(32.0), {}, "an ended rest is not handed over")
        fresh = RepoStatusStore(self.files, self.spawner, self.store.rests(32.0))
        fresh.retain({A: "/a"}, 32.0)
        self.assertEqual(fresh.status(A), RepoStatus("main"))
        self.assertEqual(fresh.next_tick_s(), 0.0)

    def test_a_new_store_takes_over_the_rests_of_entries_dropped_before_it(self) -> None:
        self.timed_out()
        self.clock.now = 3.0
        self.retain()
        self.assertEqual(self.store.rests(4.0), {A: 32.0}, "the rest of the dropped entry")
        self.store.close()
        later = RepoStatusStore(self.files, self.spawner, self.store.rests(4.0))
        later.retain({A: "/a"}, 10.0)
        self.assertEqual(later.status(A), RepoStatus("main", dirty=Dirty.UNKNOWN))
        self.assertIsNone(later.next_tick_s())
        self.assertRestsUntil32(later)
        self.assertEqual(self.store.rests(32.0), {}, "an ended rest is not handed over")


_HEADS: Final = (MAIN, TOPIC, b"not a ref\n")
_FACTS: Final = {MAIN: RepoStatus("main"), TOPIC: RepoStatus("topic")}
"""What the reference model reads of each HEAD: a plain table, not the facts reader."""
_RESULTS: Final = (Dirty.CLEAN, Dirty.DIRTY, Dirty.UNKNOWN)
_TIMEOUT_S: Final = 2.0
_BACKOFF_S: Final = 30.0
"""The issue's numbers, written out rather than taken from the store, so the model checks them too."""
_WAITS: Final = (0.01, 0.5, 1.5, 2.0, 30.0)


@dataclass
class _ModelEntry:
    """A plain per-repository model of a store entry."""

    facts: RepoStatus | None
    dirty: Dirty = Dirty.NOT_YET_CHECKED
    due: bool = False
    running: bool = False
    rerun: bool = False
    finished: Dirty | None = None
    """The result of the running check once the test finished it; collected at the next tick."""
    started_at: float = 0.0
    quiet_until: float = 0.0
    """Touches before this start no check: its check timed out, or it was added again while it rested."""

    def status(self) -> RepoStatus | None:
        return None if self.facts is None else replace(self.facts, dirty=self.dirty)

    def schedule(self) -> None:
        if self.facts is None:
            return
        if self.running:
            self.rerun = True
        else:
            self.due = True


class _Model:
    """The store as plainly as it can be said: entries in the order added, each with its check's state."""

    def __init__(self, heads: dict[str, bytes]) -> None:
        self.heads = heads
        self.entries: dict[str, _ModelEntry] = {}
        self.rests: dict[str, float] = {}
        """When the rest of each git directory dropped ends, ended ones kept: adding one again tells them apart."""
        self.now = 0.0
        """The time the test has reached, on the clock both are given."""

    def statuses(self) -> dict[str, RepoStatus | None]:
        return {git_dir: entry.status() for git_dir, entry in self.entries.items()}

    def retain(self, git_dirs: list[str], now: float) -> None:
        for git_dir, entry in self.entries.items():
            if git_dir not in git_dirs:
                self.rests[git_dir] = entry.quiet_until
        self.entries = {git_dir: entry for git_dir, entry in self.entries.items() if git_dir in git_dirs}
        for git_dir in git_dirs:
            if git_dir not in self.entries:
                entry = self.entries[git_dir] = _ModelEntry(_FACTS.get(self.heads[git_dir]))
                entry.quiet_until = self.rests.get(git_dir, 0.0)
                if now < entry.quiet_until:
                    entry.dirty = Dirty.UNKNOWN
                else:
                    entry.schedule()

    def touch(self, git_dir: str, now: float) -> None:
        entry = self.entries.get(git_dir)
        if entry is not None:
            entry.facts = _FACTS.get(self.heads[git_dir])
            if now >= entry.quiet_until:
                entry.schedule()

    def tick(self, now: float) -> None:
        for entry in self.entries.values():
            if entry.running and entry.finished is not None:
                entry.dirty, entry.finished, entry.running = entry.finished, None, False
                if entry.rerun:
                    entry.rerun, entry.due = False, True
            elif entry.running and now - entry.started_at >= _TIMEOUT_S:
                entry.dirty, entry.running, entry.rerun = Dirty.UNKNOWN, False, False
                entry.quiet_until = now + _BACKOFF_S
        due = next((entry for entry in self.entries.values() if entry.due), None)
        if due is not None:
            due.due, due.running, due.started_at = False, True, now

    def resting(self, now: float) -> dict[str, float]:
        """What `RepoStatusStore.rests(now)` returns: dropped entries' rests and live entries' still running."""
        dropped = {git_dir: until for git_dir, until in self.rests.items() if git_dir not in self.entries}
        live = {git_dir: entry.quiet_until for git_dir, entry in self.entries.items()}
        return {git_dir: until for git_dir, until in (dropped | live).items() if until > now}

    def next_tick_s(self) -> float | None:
        if any(entry.due for entry in self.entries.values()):
            return 0.0
        return CHECK_POLL_S if any(entry.running for entry in self.entries.values()) else None


class DifferentialTest(unittest.TestCase):
    """Random sequences of touch, retain, tick, waits, finished checks and branch switches, against the plain model."""

    SEED = int(os.environ.get("REPO_STATUS_STORE_SEED", "2026120904"))

    def test_the_store_does_what_the_plain_model_does(self) -> None:
        rng = random.Random(self.SEED)
        for case in range(300):
            with self.subTest(seed=self.SEED, case=case):
                self.run_case(rng, f"seed {self.SEED} (REPO_STATUS_STORE_SEED), case {case}")

    def run_case(self, rng: random.Random, name: str) -> None:
        files = FakeRepoFiles({git_dir: rng.choice(_HEADS) for git_dir in PLACES})
        spawner = FakeSpawner()
        store = RepoStatusStore(files, spawner)
        model = _Model(files.heads)
        steps: list[str] = []
        for _ in range(40):
            before, version = model.statuses(), store.version
            steps.append(self.random_step(rng, store, model, spawner))
            where = f"{name}, after {steps}"
            self.assertEqual({git_dir: store.status(git_dir) for git_dir in model.entries}, model.statuses(), where)
            self.assertTrue(all(store.status(git_dir) is None for git_dir in PLACES.keys() - model.entries), where)
            self.assertEqual(store.version != version, model.statuses() != before, f"version moved? {where}")
            running = sorted(check.work_tree for check in spawner.running())
            expected = sorted(PLACES[git_dir] for git_dir, entry in model.entries.items() if entry.running)
            self.assertEqual(running, expected, f"one live check per running entry, the rest closed: {where}")
            self.assertEqual(store.next_tick_s(), model.next_tick_s(), where)
            self.assertEqual(store.rests(model.now), model.resting(model.now), where)

    def random_step(self, rng: random.Random, store: RepoStatusStore, model: _Model, spawner: FakeSpawner) -> str:
        """One random step on both; what it was."""
        step = rng.choice(("touch", "touch", "retain", "tick", "tick", "tick", "finish", "finish", "switch", "wait"))
        git_dir = rng.choice(list(PLACES))
        if step == "touch":
            store.touch(git_dir, model.now)
            model.touch(git_dir, model.now)
            return f"touch {git_dir}"
        if step == "retain":
            kept = [place for place in PLACES if rng.random() < 0.7]
            store.retain({place: PLACES[place] for place in kept}, model.now)
            model.retain(kept, model.now)
            return f"retain {kept}"
        if step == "tick":
            store.tick(model.now)
            model.tick(model.now)
            return "tick"
        if step == "wait":
            wait_s = rng.choice(_WAITS)
            model.now += wait_s
            return f"wait {wait_s} s"
        if step == "finish":
            return self.finish_one(rng, model, spawner)
        model.heads[git_dir] = rng.choice(_HEADS)
        return f"switch {git_dir} to {model.heads[git_dir]!r}"

    def finish_one(self, rng: random.Random, model: _Model, spawner: FakeSpawner) -> str:
        """Finish a random running check that has no result yet, if any, with a random result."""
        unfinished = [check for check in spawner.running() if check.outcome is None]
        if not unfinished:
            return "finish nothing"
        check, result = rng.choice(unfinished), rng.choice(_RESULTS)
        check.finish(result)
        git_dir = next(git_dir for git_dir, work_tree in PLACES.items() if work_tree == check.work_tree)
        model.entries[git_dir].finished = result
        return f"finish {git_dir} {result.name}"


if __name__ == "__main__":
    unittest.main()
