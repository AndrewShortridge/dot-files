"""Workspaces adapter: the Workspaces port over a kitty transport, the one place that speaks kitty's language.

It reads Workspaces off the `ls` tree (kitty_snapshot), switches with
`goto_session`, creates them with `launch --add-to-session`, saves their
recipes with `save_as_session`, docks the Sidebar with `launch`, and hands
focus back through the Workspace kitten.

The Sidebar is an `os-window-dock` that never takes focus by itself, found by
its user var. It joins no session (no `--cwd=current`/`--add-to-session`), so
closing a Workspace never closes it, and `ksession_skip` keeps it out of
ksession's saved sessions.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from kitty_workspaces.domain import OSWindowSnapshot
from kitty_workspaces.kitten_command import SIDEBAR_RELEASE, kitten_action
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR, os_window_snapshot, sidebar_window_ids
from kitty_workspaces.transports import Transport

RECIPES_DIR: Final = "workspaces"
"""The directory of Workspace recipes, relative to kitty's config dir."""
RECIPE_SUFFIX: Final = ".kitty-session"
SESSION_SKIP_VAR: Final = "ksession_skip"
SIDEBAR_PROGRAM: Final = str(Path(__file__).resolve().parent.parent / "sidebar.py")
LAUNCH_ARGS: Final = (
    "--type=os-window-dock",
    "--dock-edge=left",
    "--dock-size=24",
    "--dock-skip-focus",
    f"--var={SIDEBAR_VAR}=1",
    f"--var={SESSION_SKIP_VAR}=1",
    shlex.quote(SIDEBAR_PROGRAM),
)


def kitty_argument(text: str) -> str:
    """`text` as one argument of a mappable action, which kitty turns back into exactly `text`.

    kitty splits the action shell-style, then expands `$VAR` even inside quotes; `$$` is a literal `$`.
    """
    return shlex.quote(text).replace("$", "$$")


def session_argument(name: str) -> str:
    """`name` as a `goto_session` argument that kitty turns back into exactly `name`: its Workspace recipe's path.

    kitty resolves the argument as a session file path under its config dir and
    takes the file stem as the session name, switching to that session when it
    is open and opening the file otherwise. As a bare name, a Workspace named
    like a directory there (e.g. `scripts`) would open the session picker, a
    leading `-` reads as an option or `goto_session -N`, and a leading `~` is
    expanded; `workspaces/<name>.kitty-session` has the same stem and none of
    those readings.
    """
    return kitty_argument(f"{RECIPES_DIR}/{name}{RECIPE_SUFFIX}")


def session_match(name: str) -> str:
    """A kitty search expression matching the windows of exactly the Workspace `name`.

    `session:` takes a regular expression searched for in the session name, so
    it is escaped and anchored. Quoting keeps spaces inside the one search
    term; within the quotes the search parser reads `\\\\` and `\\"` as `\\` and `"`.
    """
    pattern = f"^{re.escape(name)}\\Z"
    return 'session:"' + pattern.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass(frozen=True, slots=True)
class KittyWorkspaces:
    transport: Transport

    def os_window(self, window_id: int | None) -> OSWindowSnapshot | None:
        return os_window_snapshot(self.transport.ls(), window_id=window_id)

    def switch_to(self, name: str) -> None:
        self.transport.action("goto_session", session_argument(name))

    def create(self, name: str, cwd: str) -> None:
        # The tab joins the session named; switching then makes it kitty's active session too.
        self.transport.action(
            "launch", "--type=tab", kitty_argument(f"--cwd={cwd}"), kitty_argument(f"--add-to-session={name}")
        )
        self.switch_to(name)

    def save_recipe(self, name: str, recipes_dir: Path) -> None:
        # Never --use-foreground-process: reopening the recipe would re-run whatever each shell was running.
        recipe = recipes_dir / f"{name}{RECIPE_SUFFIX}"
        self.transport.action(
            "save_as_session",
            "--save-only",
            kitty_argument(f"--match={session_match(name)}"),
            kitty_argument(str(recipe)),
        )

    def sidebar_window_ids(self) -> tuple[int, ...]:
        return sidebar_window_ids(self.transport.ls())

    def dock_sidebar(self) -> None:
        # The `launch` action lands in the active window's tab: the focused OS window, else the last focused one.
        self.transport.action("launch", *LAUNCH_ARGS)

    def close_window(self, window_id: int) -> None:
        self.transport.close_window(window_id)

    def release_sidebar_focus(self) -> None:
        self.transport.action(*kitten_action(SIDEBAR_RELEASE))
