"""Create overlay: the composition root of `g c`, asking for a new Workspace's name in a kitty overlay.

  launch --type=overlay --cwd=current /home/andrew/.config/kitty/scripts/workspace_create.py

`--cwd=current` starts it in the directory of the window it covers, which is
where the new Workspace opens. It reaches kitty over $KITTY_LISTEN_ON, as the
Sidebar does.
"""

from __future__ import annotations

import os
from typing import Final

from kitty_remote.client import KittyRemoteControl

from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.create import create
from kitty_workspaces.line_prompt import open_prompt
from kitty_workspaces.transports import SocketTransport

_PROG: Final = "workspace_create"


def main() -> int:
    """Ask for the name and create the Workspace; a failure stays on screen until Enter."""
    try:
        address = os.environ["KITTY_LISTEN_ON"]
        window_id = int(os.environ["KITTY_WINDOW_ID"])
    except KeyError as missing:
        print(f"{_PROG}: ${missing.args[0]} is not set: run it in a kitty overlay with remote control (listen_on)")
        return 1
    workspaces = KittyWorkspaces(SocketTransport(address, KittyRemoteControl()))
    with open_prompt(os.ctermid()) as prompt:
        try:
            create(workspaces, prompt, os.getcwd(), window_id)
        except Exception as error:  # anything: the overlay closes when this exits, so say it here first
            prompt.tell(f"{_PROG}: {error}")
            prompt.ask("Press Enter to close ")
            return 1
    return 0
