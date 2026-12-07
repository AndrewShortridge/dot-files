"""Workspace recency of one kitty process: which Workspaces were active last, and how often each was switched to. Pure, no I/O.

The refresh watcher (kitty_workspaces_watcher) records the Workspace of every
window kitty focuses. A Workspace other than the one recorded last bumps a
monotonic counter (Zed's `activated_at`) and that Workspace's switch count, so
every switch counts, whatever made it: the leader keys, the Sidebar, the
Workspace picker or kitty's own `goto_session`. Focusing another window of the
same Workspace, or a window of no Workspace, records nothing. A Workspace keeps
its entry after it closes; at most CAPACITY Workspaces are kept, the least
recent dropped first. In the Main kitty the snapshot pass saves the recency in
the snapshot index and the restore loads it back; every other kitty keeps it
in memory only.

Why this module sits beside the watcher and not in the kitty_workspaces
package: the Workspace kitten runs in kitty's process, but kitten_loading
imports kitty_workspaces afresh for it (on its first run and after any source
change), so module state there would be a second, empty copy. kitty imports
this module once, with the watcher, and keeps it for its whole life, so
PROCESS_RECENCY is the one record that the watcher writes and the kitten reads,
up to date with the last focus change. Reading the snapshot index instead would
lag a pass behind and exist only in the Main kitty. Like the watcher, a change
to this file takes effect after a kitty restart.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

CAPACITY: Final = 64
"""The most Workspaces the recency keeps."""


@dataclass(frozen=True, slots=True)
class RecencyEntry:
    """One Workspace's recency."""

    activated_at: int
    """The counter's value when the Workspace last became active: the higher, the more recent."""
    count: int
    """How many times the Workspace was switched to."""


class WorkspaceRecency:
    """The Workspace recency of one kitty, fed with the Workspace of each focused window."""

    def __init__(self, capacity: int = CAPACITY) -> None:
        self._capacity = capacity
        self._entries: dict[str, RecencyEntry] = {}
        """Ordered from least to most recent."""
        self._counter = 0
        self._current: str | None = None

    def activated(self, name: str | None) -> bool:
        """Record that a window of the Workspace `name` (None: of no Workspace) has focus; whether recency changed."""
        if name is None or name == self._current:
            return False
        self._counter += 1
        previous = self._entries.pop(name, None)
        self._entries[name] = RecencyEntry(self._counter, 1 if previous is None else previous.count + 1)
        self._current = name
        if len(self._entries) > self._capacity:
            del self._entries[next(iter(self._entries))]
        return True

    def entries(self) -> Mapping[str, RecencyEntry]:
        """Each Workspace's recency, read-only, from least to most recent; it follows later switches."""
        return MappingProxyType(self._entries)

    def load(self, entries: Mapping[str, RecencyEntry]) -> None:
        """Replace the recency with `entries` (saved before a restart); the most recent of them is the current one."""
        ordered = sorted(entries.items(), key=lambda item: item[1].activated_at)[len(entries) - self._capacity :]
        self._entries.clear()
        self._entries.update(ordered)
        self._current = ordered[-1][0] if ordered else None
        # Later switches stay above every loaded value and every value this process handed out before.
        self._counter = max(self._counter, ordered[-1][1].activated_at if ordered else 0)


PROCESS_RECENCY: Final = WorkspaceRecency()
"""This kitty's Workspace recency: the watcher records into it, the Workspace kitten reads it."""
