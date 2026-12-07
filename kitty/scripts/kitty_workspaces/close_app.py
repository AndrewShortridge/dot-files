"""Close prompt: the composition root of `g x` on an Ad-hoc Workspace, asking in a kitty overlay whether to save first.

  workspace_close.py <recipes dir> <Workspace name>

The Workspace kitten launches it over the active window (close.close_active,
through the adapter's `ask_to_close`). It reaches kitty as prompt_overlay says.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Final

from kitty_workspaces.close import ask_and_close
from kitty_workspaces.prompt_overlay import converse

_PROG: Final = "workspace_close"


def main(args: Sequence[str]) -> int:
    """Ask, then save and close the Workspace as answered; a failure stays on screen until Enter."""
    match args:
        case [recipes_dir, name]:
            return converse(
                _PROG, lambda workspaces, prompt: ask_and_close(workspaces, prompt, name, Path(recipes_dir))
            )
        case _:
            print(f"usage: {_PROG}.py <recipes dir> <Workspace name>; got {' '.join(args)!r}")
            return 2
