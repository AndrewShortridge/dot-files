"""flock locks: the ToggleLock adapter over one lock file per Drawer group, and the one-file lock it is built on.

`try_flock` is shared: the Drawer takes it for the length of one toggle, the
Main kitty (kitty_workspaces.main_kitty) for its whole life.
"""

from __future__ import annotations

import fcntl
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.naming import user_group_name


@contextmanager
def try_flock(path: Path) -> Generator[bool, None, None]:
    """Take the exclusive lock on the file `path`, created if missing, without waiting; yields whether it was taken.

    The lock lasts while the context is open, and the kernel drops it when the process ends, a crash included.
    """
    with path.open("a") as lock_file:
        try:
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


@dataclass(frozen=True, slots=True)
class FlockToggleLock:
    lock_dir: Path
    uid: int

    def lock_path(self, group: DrawerGroup) -> Path:
        # The uid keeps users apart when the lock directory is the shared /tmp.
        return self.lock_dir / f"{user_group_name(self.uid, group)}.lock"

    @contextmanager
    def try_acquire(self, group: DrawerGroup) -> Generator[bool, None, None]:
        with try_flock(self.lock_path(group)) as acquired:
            yield acquired
