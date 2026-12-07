"""Main kitty: which kitties may become it, and the lifetime lock only one of them holds."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from kitty_workspaces.main_kitty import MainKittyLock, StartupFacts, claim, lock_path, may_be_main_kitty

PLAIN = StartupFacts(is_panel=False, session="", program=())


class EligibilityTest(unittest.TestCase):
    def test_a_plain_kitty_may_be_the_main_kitty(self) -> None:
        for session in ("", "none"):
            with self.subTest(session=session):
                self.assertTrue(may_be_main_kitty(StartupFacts(is_panel=False, session=session, program=())))

    def test_drawers_and_kitties_started_with_a_session_or_a_program_may_not(self) -> None:
        for facts in (
            StartupFacts(is_panel=True, session="", program=()),
            StartupFacts(is_panel=False, session="/home/u/work.kitty-session", program=()),
            StartupFacts(is_panel=False, session="", program=("nvim", "notes.md")),
        ):
            with self.subTest(facts=facts):
                self.assertFalse(may_be_main_kitty(facts))


class LockTest(unittest.TestCase):
    def setUp(self) -> None:
        runtime = tempfile.TemporaryDirectory()
        self.addCleanup(runtime.cleanup)
        self.runtime = Path(runtime.name)
        self.environ = {"XDG_RUNTIME_DIR": runtime.name}

    def claim(self, facts: StartupFacts = PLAIN) -> MainKittyLock | None:
        lock = claim(facts, self.environ)
        if lock is not None:
            self.addCleanup(lock.release)
        return lock

    def test_the_first_plain_kitty_holds_the_lock_and_a_second_does_not_get_it(self) -> None:
        first = self.claim()
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.path, lock_path(self.runtime, os.getuid()))

        self.assertIsNone(self.claim())

    def test_the_lock_is_held_until_released_then_the_next_plain_kitty_gets_it(self) -> None:
        first = self.claim()
        assert first is not None
        self.assertIsNone(self.claim())

        first.release()

        self.assertIsNotNone(self.claim())

    def test_a_kitty_that_may_not_be_the_main_kitty_never_takes_the_lock(self) -> None:
        self.assertIsNone(self.claim(StartupFacts(is_panel=True, session="", program=())))

        self.assertIsNotNone(self.claim())

    def test_users_sharing_a_lock_directory_hold_their_own_locks(self) -> None:
        mine = MainKittyLock(lock_path(self.runtime, 1000))
        theirs = MainKittyLock(lock_path(self.runtime, 1001))
        self.addCleanup(mine.release)
        self.addCleanup(theirs.release)

        self.assertTrue(mine.take())
        self.assertTrue(theirs.take())


if __name__ == "__main__":
    unittest.main()
