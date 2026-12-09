"""Kitty recipes: the save use case's Recipes port, run inside kitty's process by the Workspace kitten.

A recipe is captured the way a snapshot pass captures a Workspace: kitty's
tab and window objects are read through the kitty object reader
(kitty_objects), or through one in-process `ls` (ls_reader) when that reader
reports kitty changed. Each window's directory and command line are what its
shell last reported through shell integration (kitty_workspaces_reports,
which the watcher keeps in every kitty, so this works the same in a kitty
that is not the Main kitty); a window that never reported is read from its
terminal's foreground process in /proc. Only the windows of the Workspace
saved are read in full.

kitty's own `save_as_session` is not used: it serializes every tab of the
kitty and reads the whole of /proc for each window, all on kitty's main
thread (207-511 ms measured, ADR-0002).

The Resumable program rules are loaded on each save (29 us). The recipe is
written atomically into the recipes directory (snapshot_files), then the
Sidebar is told (kitty_workspaces_recipes), so its `+` goes at once.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from kitty_workspaces_recipes import recipes_changed
from kitty_workspaces_reports import PROCESS_REPORTS, WindowReportStore

from kitty_workspaces.adapter import recipe_path
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.kitty_read import KittyRead, WindowReports
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.recipe_files import kitty_recipes_dir
from kitty_workspaces.resumable_programs import ResumableRules, load_rules
from kitty_workspaces.save import CapturedWorkspace
from kitty_workspaces.snapshot_files import write_atomically
from kitty_workspaces.transports import BossTransport, RemoteControlBoss


@dataclass(frozen=True, slots=True)
class KittyRecipes:
    """The Workspace recipes of the kitty whose Boss is `boss`."""

    boss: RemoteControlBoss
    reports: WindowReportStore = PROCESS_REPORTS
    """The shell-integration reports of this kitty (kitty_workspaces_reports)."""
    tell_sidebar: Callable[[], None] = recipes_changed

    def directory(self) -> Path:
        return kitty_recipes_dir()

    def capture(self, name: str | None) -> CapturedWorkspace | None:
        reports = WindowReports(cwds=self.reports.cwds, commands=self.reports.commands)
        try:
            return captured(KittyObjectReader(self.boss).read, name, reports)
        except KittyInternalsChanged:
            # kitty_objects wrote the reason to kitty's stderr; `ls` reads the same Workspace, only slower.
            return captured(LsReader(BossTransport(self.boss)).read, name, reports)

    def rules(self) -> ResumableRules:
        return load_rules()

    def write(self, directory: Path, name: str, text: str) -> None:
        write_atomically(recipe_path(directory, name), text)

    def changed(self) -> None:
        self.tell_sidebar()


def captured(read: Callable[[], KittyRead], name: str | None, reports: WindowReports) -> CapturedWorkspace | None:
    """The open Workspace `name` (None: the active one) from `read`, its windows completed by `reports`."""
    kitty = read()
    target = kitty.active_workspace() if name is None else name
    tabs = None if target is None else kitty.workspaces().get(target)
    if target is None or tabs is None:
        return None
    return CapturedWorkspace(target, tuple(tab.capture(reports) for tab in tabs))
