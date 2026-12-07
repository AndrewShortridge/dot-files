"""Prompt overlays: what the Workspace overlays share (`g c` creates, `g x` on an Ad-hoc Workspace closes).

Each is a program kitty runs in an overlay window, talking to the user on its
tty (line_prompt) and reaching kitty over $KITTY_LISTEN_ON, as the Sidebar
does. The overlay closes when its program exits, so a failure is said there
first and stays on screen until Enter.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from kitty_remote.client import KittyRemoteControl

from kitty_workspaces.adapter import KittyWorkspaces
from kitty_workspaces.create import Prompt
from kitty_workspaces.line_prompt import open_prompt
from kitty_workspaces.ports import Workspaces
from kitty_workspaces.transports import SocketTransport


def kitty_variable(prog: str, name: str) -> str | None:
    """The environment variable `name` kitty sets in its windows; None, after saying why, when it is not set."""
    value = os.environ.get(name)
    if value is None:
        print(f"{prog}: ${name} is not set: run it in a kitty overlay with remote control (listen_on)")
    return value


def converse(prog: str, conversation: Callable[[Workspaces, Prompt], None]) -> int:
    """Run `conversation` with the Workspaces of the kitty this overlay is in and its tty; the exit status."""
    address = kitty_variable(prog, "KITTY_LISTEN_ON")
    if address is None:
        return 1
    workspaces = KittyWorkspaces(SocketTransport(address, KittyRemoteControl()))
    with open_prompt(os.ctermid()) as prompt:
        try:
            conversation(workspaces, prompt)
        except Exception as error:  # anything: the overlay closes when this exits, so say it here first
            prompt.tell(f"{prog}: {error}")
            prompt.ask("Press Enter to close ")
            return 1
    return 0
