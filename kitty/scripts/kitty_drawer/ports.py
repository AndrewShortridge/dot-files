"""Ports the Drawer toggle depends on; adapters live in their own modules."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Protocol

from kitty_drawer.domain import DrawerGroup


class DrawerStartError(Exception):
    """The Drawer could not be started; the reason is in the group's log."""

    def __init__(self, log_path: Path) -> None:
        super().__init__(f"the Drawer failed to start, see {log_path}")
        self.log_path = log_path


class DrawerBackend(Protocol):
    """Keeps what runs in a Drawer alive while the Drawer is closed.

    Only what the toggle uses today; lifecycle operations (is_alive, kill,
    reap_orphans) join it with the first use case that needs them.
    """

    def attach_argv(self, group: DrawerGroup, cwd: str) -> list[str]:
        """Command run inside the Drawer: attach to the group's session, creating it in `cwd` if needed."""
        ...


class DrawerWindow(Protocol):
    """The Drawer on screen: a window of its own, one per Drawer group."""

    def is_open(self, group: DrawerGroup) -> bool: ...

    def open(self, group: DrawerGroup, argv: Sequence[str]) -> None:
        """Start the group's Drawer running `argv`; raises DrawerStartError if it cannot be started."""
        ...

    def close(self, group: DrawerGroup) -> None:
        """Ask the group's Drawer to close; a no-op when it is already gone."""
        ...


class ToggleLock(Protocol):
    """Serialises toggles of one Drawer group across processes."""

    def try_acquire(self, group: DrawerGroup) -> AbstractContextManager[bool]:
        """Enter to try the group's lock without waiting; yields whether it was taken, released on exit."""
        ...
