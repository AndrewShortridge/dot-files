"""Main kitty: the one kitty process that restores the Workspace snapshots at start-up and keeps them up to date.

A kitty may become the Main kitty only when it is a plain kitty: not a panel
kitty (a Drawer), and started with neither a session (`--session`, or
`startup_session` in kitty.conf) nor a program. Such a kitty then tries once,
at load, to take a lock file in `$XDG_RUNTIME_DIR` named with the uid, and
holds it for its whole life. The first plain kitty therefore wins; a second
one started while it runs gets no lock and keeps no snapshots. The kernel
drops the lock with the process, so after a crash the next plain kitty
becomes the Main kitty.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from kitty_drawer.flock_lock import try_flock

_NO_SESSION = ("", "none")
"""What kitty's `--session` and `startup_session` hold when no session is used (`none` overrides kitty.conf)."""


@dataclass(frozen=True, slots=True)
class StartupFacts:
    """How a kitty process was started, as far as Main kitty eligibility goes."""

    is_panel: bool
    session: str
    """The session kitty started with: `--session`, else kitty.conf's `startup_session`; '' when none."""
    program: Sequence[str]
    """The program on kitty's command line; empty when kitty started the user's shell."""


def may_be_main_kitty(facts: StartupFacts) -> bool:
    """Whether a kitty started this way may become the Main kitty: a plain kitty, not a Drawer or a side window."""
    return not facts.is_panel and facts.session in _NO_SESSION and not facts.program


def lock_dir(environ: Mapping[str, str]) -> Path:
    """Where the Main kitty lock lives: `$XDG_RUNTIME_DIR`, else the temporary directory (as the Drawer's locks)."""
    return Path(environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())


def lock_path(directory: Path, uid: int) -> Path:
    # The uid keeps users apart when the lock directory is the shared /tmp.
    return directory / f"kitty-workspaces-main-{uid}.lock"


class MainKittyLock:
    """The Main kitty lock, held from `take` until `release` or the end of the process."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._held = ExitStack()

    def take(self) -> bool:
        """Take the lock without waiting; whether this process now holds it."""
        taken = self._held.enter_context(try_flock(self.path))
        if not taken:
            self._held.close()
        return taken

    def release(self) -> None:
        self._held.close()


def claim(facts: StartupFacts, environ: Mapping[str, str] = os.environ) -> MainKittyLock | None:
    """The held Main kitty lock when this kitty is the Main kitty; None when it may not be or another kitty is."""
    if not may_be_main_kitty(facts):
        return None
    lock = MainKittyLock(lock_path(lock_dir(environ), os.getuid()))
    return lock if lock.take() else None
