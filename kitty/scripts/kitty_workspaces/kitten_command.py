"""The Workspace kitten as a kitty action: its path and its subcommands, named once.

  kitten /home/andrew/.config/kitty/scripts/workspace_kitten.py <subcommand>

`kitten_app.run` matches on these subcommands; the Sidebar and the tests
send them through `kitten_action`.
"""

from __future__ import annotations

import shlex
from pathlib import Path
from typing import Final

KITTEN_PATH: Final = str(Path(__file__).resolve().parent.parent / "workspace_kitten.py")

NEXT: Final = "next"
PREVIOUS: Final = "previous"
SELECT: Final = "select"
"""Takes the Workspace number: `select N`."""
SIDEBAR_TOGGLE: Final = "sidebar-toggle"
SIDEBAR_FOCUS: Final = "sidebar-focus"
SIDEBAR_RELEASE: Final = "sidebar-release"
SAVE_RECIPE: Final = "save-recipe"
"""Saves the active Workspace as its Workspace recipe."""


def kitten_action(*subcommand: str) -> tuple[str, ...]:
    """The mappable action running the Workspace kitten's `subcommand`, quoted for kitty's action parser."""
    return ("kitten", shlex.quote(KITTEN_PATH), *subcommand)
