"""flock toggle lock: the ToggleLock adapter over one lock file per Drawer group."""

from __future__ import annotations

import fcntl
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.naming import user_group_name


@dataclass(frozen=True, slots=True)
class FlockToggleLock:
    lock_dir: Path
    uid: int

    def lock_path(self, group: DrawerGroup) -> Path:
        # The uid keeps users apart when the lock directory is the shared /tmp.
        return self.lock_dir / f"{user_group_name(self.uid, group)}.lock"

    @contextmanager
    def try_acquire(self, group: DrawerGroup) -> Generator[bool, None, None]:
        with self.lock_path(group).open("a") as lock_file:
            try:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
            else:
                yield True
