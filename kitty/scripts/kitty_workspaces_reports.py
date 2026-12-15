"""What the windows of one kitty process reported through shell integration: each one's directory and running command.

The refresh watcher (kitty_workspaces_watcher) stores, in every kitty, the
directory a shell reports (`on_cwd_change`, OSC 7) and the command line it
starts, until the command stops (`on_cmd_startstop`), and forgets a window
when it closes. In the Main kitty it stores them through the change tracker,
which also marks the window's Workspace changed. Two readers use them, both
in kitty's process: the snapshot pass, and the Workspace kitten's
`save-recipe` (`g s`), so a recipe saved in any kitty, the Main kitty or not,
captures each window as a snapshot does. A window that never reported (a
kitty without shell integration, a window launched straight into a program)
is read from the system instead (kitty_workspaces.kitty_objects).

Why this module sits beside the watcher and not in the kitty_workspaces
package: see kitty_workspaces_recency. The Workspace kitten imports
kitty_workspaces afresh, but this module only once, with the watcher, so
PROCESS_REPORTS is the one store the watcher writes and the kitten reads. Like
the watcher, a change to this file takes effect after a kitty restart.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Final


class WindowReportStore:
    """The directory and running command each window of one kitty last reported, by window id."""

    def __init__(self) -> None:
        self._cwds: dict[int, str] = {}
        self._commands: dict[int, str] = {}

    @property
    def cwds(self) -> Mapping[int, str]:
        """The directory each window last reported; it follows later reports."""
        return self._cwds

    @property
    def commands(self) -> Mapping[int, str]:
        """The command line each window's shell is running; it follows later reports."""
        return self._commands

    def cwd_reported(self, window_id: int, cwd: str) -> None:
        self._cwds[window_id] = cwd

    def command_started(self, window_id: int, cmdline: str) -> None:
        self._commands[window_id] = cmdline

    def command_stopped(self, window_id: int) -> None:
        self._commands.pop(window_id, None)

    def forget(self, window_id: int) -> None:
        """The window closed: drop what it reported."""
        self._cwds.pop(window_id, None)
        self._commands.pop(window_id, None)

    def keep_only(self, window_ids: Collection[int]) -> None:
        """Drop what every window not in `window_ids` reported: those windows are gone."""
        for store in (self._cwds, self._commands):
            for window_id in store.keys() - window_ids:
                del store[window_id]


PROCESS_REPORTS: Final = WindowReportStore()
"""This kitty's shell-integration reports: the watcher stores them, the snapshot pass and `g s` read them."""
