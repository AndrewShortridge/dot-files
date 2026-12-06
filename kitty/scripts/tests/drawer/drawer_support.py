"""Test support for the Drawer tests: the live tests' tmux fixture."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.tmux_backend import TmuxBackend, session_name


def end_backend_session(backend: TmuxBackend, group: DrawerGroup) -> None:
    """End the group's Drawer backend session if it exists."""
    subprocess.run(
        [
            backend.tmux,
            "-L",
            backend.server,
            "kill-session",
            "-t",
            f"={session_name(group)}",
        ],
        capture_output=True,
        check=False,
    )


def remove_backend_server(backend: TmuxBackend) -> None:
    """Stop the backend's tmux server and remove the socket file tmux leaves behind."""
    subprocess.run(
        [backend.tmux, "-L", backend.server, "kill-server"],
        capture_output=True,
        check=False,
    )
    tmux_tmpdir = Path(os.environ.get("TMUX_TMPDIR") or "/tmp")
    (tmux_tmpdir / f"tmux-{os.getuid()}" / backend.server).unlink(missing_ok=True)
