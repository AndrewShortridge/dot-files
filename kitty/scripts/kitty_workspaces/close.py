"""Close use case: `g x` closes the active Workspace, first offering to save a recipe when it is an Ad-hoc Workspace.

A Workspace with a Workspace recipe closes at once: `g o` opens it again. An
Ad-hoc Workspace would be gone for good, so `g x` opens the close prompt
(close_app, an overlay over the active window) instead, which asks whether to
save its recipe first: y saves it, then closes the Workspace; N (or Enter)
closes it; Esc leaves it open. On a tab of no Workspace, `g x` does what
kitty's own `close_session .` does there: nothing but the bell. Closing asks
first when a window is busy, as kitty's `close_session` always has.

Closing a Workspace's last tab by hand never asks: only `g x` runs this.
"""

from __future__ import annotations

from pathlib import Path

from kitty_workspaces.create import YES, Prompt
from kitty_workspaces.ports import Workspaces


def close_question(name: str) -> str:
    """What the close prompt asks before closing the Ad-hoc Workspace `name`."""
    return f"Close Ad-hoc Workspace {name}: save recipe first? [y/N/Esc] "


def close_active(workspaces: Workspaces, recipes_dir: Path) -> None:
    """Close the active Workspace of the OS window kitty acts on, or ask first when it has no recipe in `recipes_dir`."""
    here = workspaces.os_window(None)
    name = None if here is None else here.active_workspace
    if name is None or workspaces.has_recipe(name, recipes_dir):
        workspaces.close(name)
    else:
        workspaces.ask_to_close(name, recipes_dir)


def ask_and_close(workspaces: Workspaces, prompt: Prompt, name: str, recipes_dir: Path) -> None:
    """Ask whether to save the Ad-hoc Workspace `name`'s recipe in `recipes_dir` first, then close it; or cancel."""
    answer = prompt.ask(close_question(name))
    if answer is None:
        return
    if answer.strip().lower() in YES:
        workspaces.save_recipe(name, recipes_dir)
    workspaces.close(name)
