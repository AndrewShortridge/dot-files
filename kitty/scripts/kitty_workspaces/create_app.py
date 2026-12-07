"""Create overlay: the composition root of `g c`, asking for a new Workspace's name in a kitty overlay.

  launch --type=overlay --cwd=current /home/andrew/.config/kitty/scripts/workspace_create.py

`--cwd=current` starts it in the directory of the window it covers, which is
where the new Workspace opens. It reaches kitty as prompt_overlay says.
"""

from __future__ import annotations

import os
from typing import Final

from kitty_workspaces.create import create
from kitty_workspaces.prompt_overlay import converse, kitty_variable

_PROG: Final = "workspace_create"


def main() -> int:
    """Ask for the name and create the Workspace; a failure stays on screen until Enter."""
    window_id = kitty_variable(_PROG, "KITTY_WINDOW_ID")
    if window_id is None:
        return 1
    cwd = os.getcwd()
    return converse(_PROG, lambda workspaces, prompt: create(workspaces, prompt, cwd, int(window_id)))
