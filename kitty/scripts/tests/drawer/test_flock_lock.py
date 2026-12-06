"""The flock toggle lock on real lock files in a temporary directory."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.flock_lock import FlockToggleLock

GROUP = DrawerGroup("ws")


class FlockToggleLockTest(unittest.TestCase):
    def setUp(self) -> None:
        lock_dir = tempfile.TemporaryDirectory()
        self.addCleanup(lock_dir.cleanup)
        self.lock = FlockToggleLock(Path(lock_dir.name), uid=1000)

    def test_a_held_group_lock_is_not_taken_again_until_released(self) -> None:
        with self.lock.try_acquire(GROUP) as first:
            self.assertTrue(first)
            with self.lock.try_acquire(GROUP) as second:
                self.assertFalse(second)
        with self.lock.try_acquire(GROUP) as again:
            self.assertTrue(again)

    def test_groups_lock_independently(self) -> None:
        with (
            self.lock.try_acquire(GROUP) as first,
            self.lock.try_acquire(DrawerGroup("other")) as other,
        ):
            self.assertTrue(first)
            self.assertTrue(other)

    def test_users_sharing_a_lock_directory_lock_independently(self) -> None:
        other_user = FlockToggleLock(self.lock.lock_dir, uid=1001)
        with self.lock.try_acquire(GROUP) as mine, other_user.try_acquire(GROUP) as theirs:
            self.assertTrue(mine)
            self.assertTrue(theirs)


if __name__ == "__main__":
    unittest.main()
