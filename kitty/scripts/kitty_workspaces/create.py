"""Create use case: ask for a name and open a new Workspace under it, in the directory the user was in.

The new Workspace has no Workspace recipe until it is saved (save.py), so it
lives only as long as its tabs.
"""

from __future__ import annotations

from typing import Final, Protocol

from kitty_workspaces.domain import new_name_problem
from kitty_workspaces.ports import Workspaces, rows_in

NAME_QUESTION: Final = "New Workspace name (Enter on empty or Esc cancels): "
YES: Final = frozenset({"y", "yes"})
"""The answers, case and spaces aside, that say yes to a [y/N] question."""


class Prompt(Protocol):
    """A line-by-line conversation with the user."""

    def ask(self, question: str) -> str | None:
        """The line typed in answer to `question`; None when the user cancels."""
        ...

    def tell(self, message: str) -> None: ...


def create(workspaces: Workspaces, prompt: Prompt, cwd: str, window_id: int) -> None:
    """Ask until a usable name is given, then open the Workspace in `cwd`; or cancel.

    `window_id` is the asking window: names are checked against the Workspaces
    open in its OS window. An open one is refused, offering a switch to it.
    """
    while answer := prompt.ask(NAME_QUESTION):
        name = answer.strip()
        if not name:
            return
        if (problem := new_name_problem(name)) is not None:
            prompt.tell(problem)
        elif name not in {row.name for row in rows_in(workspaces, window_id)}:
            workspaces.create(name, cwd)
            return
        else:
            reply = prompt.ask(f"Workspace {name} is already open. Switch to it? [y/N] ")
            if reply is None:
                return
            if reply.strip().lower() in YES:
                workspaces.switch_to(name)
                return
