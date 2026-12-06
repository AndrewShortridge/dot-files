"""tmux Drawer backend: the only module that knows about tmux.

Every Drawer runs a session on a private tmux server (`-L`) with its own
config (tmux.conf next to this file), so the user's tmux server and config are
never touched. Closing the Drawer detaches its client; exiting the shell ends
the session, so the next show starts fresh.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.naming import NAMESPACE

SERVER: Final = NAMESPACE
CONFIG: Final = Path(__file__).with_name("tmux.conf")


def session_name(group: DrawerGroup) -> str:
    # Older tmux turns '.' into '_' in session names, which would merge groups
    # "a.b" and "a_b", and in targets '.' separates the pane. '+' is outside
    # the group alphabet, so the mapping stays one-to-one.
    return f"drawer-{group.name}".replace(".", "+")


@dataclass(frozen=True, slots=True)
class TmuxBackend:
    tmux: str
    server: str = SERVER

    def attach_argv(self, group: DrawerGroup, cwd: str) -> list[str]:
        return [
            self.tmux,
            "-L",
            self.server,
            "-f",
            str(CONFIG),
            "new-session",
            "-A",
            "-s",
            session_name(group),
            "-c",
            cwd,
        ]
