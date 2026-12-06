"""Live Workspace tests: Workspace recipes, creating and saving Workspaces, navigation and Sidebar placement in a real kitty.

Each test runs its own private kitty (live_support.LiveWorkspaceTestCase: it
shows an OS window for a moment and may take keyboard focus) holding one plain
tab, with the Workspace recipes alpha (2 tabs), `beta proj` (2 tabs) and gamma (1 tab).
Runs only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import unittest
from collections.abc import Mapping
from pathlib import Path
from typing import Final, cast

from kitty_remote.live_testing import poll, settled, type_text, wait_until
from kitty_remote.tree import Window, dock_window_ids
from kitty_workspaces.adapter import RECIPE_SUFFIX, SESSION_SKIP_VAR
from kitty_workspaces.create import NAME_QUESTION
from kitty_workspaces.kitten_command import NEXT, PREVIOUS, SAVE_RECIPE, SELECT, SIDEBAR_TOGGLE
from kitty_workspaces.kitty_snapshot import SIDEBAR_VAR
from kitty_workspaces.ports import rows_in
from live_support import ALPHA, BETA, GAMMA, REPO, LiveWorkspaceTestCase, columns, dock_text, tab_sessions

CREATE_PROGRAM: Final = REPO / "scripts" / "workspace_create.py"
FRESH: Final = "fresh"
"""A Workspace with no recipe."""


class WorkspaceRecipeTest(LiveWorkspaceTestCase):
    def test_recipes_opened_by_goto_session_tag_their_windows_with_their_own_session_names(self) -> None:
        self.open(ALPHA, BETA)

        self.assertEqual(
            [tab_sessions(tab) for tab in self.os_window()["tabs"]],
            [{""}, {ALPHA}, {ALPHA}, {BETA}, {BETA}],
        )
        self.assertEqual(self.active_sessions(), {BETA})

    def test_goto_tab_counts_only_the_active_workspace_and_tabs_of_none(self) -> None:
        self.open(ALPHA, BETA)
        plain = self.os_window()["tabs"][0]["id"]
        first, second = self.tabs_of(BETA)

        for number, expected in ((2, first), (3, second), (4, second), (1, plain)):
            with self.subTest(goto_tab=number):
                self.kitty.action("goto_tab", str(number))
                self.assertEqual(self.active_tab()["id"], expected)

    def test_reopening_an_open_recipe_switches_to_it_without_adding_tabs(self) -> None:
        self.open(ALPHA, BETA)
        tab_ids = self.tab_ids()

        self.open(ALPHA)

        self.assertEqual(self.active_sessions(), {ALPHA})
        self.assertEqual(self.tab_ids(), tab_ids)

    def test_goto_session_minus_one_flips_between_the_last_two_workspaces(self) -> None:
        self.open(ALPHA, BETA, GAMMA, BETA)

        for expected in (GAMMA, BETA, GAMMA):
            with self.subTest(expected=expected):
                self.kitty.action("goto_session", "-1")
                self.assertEqual(self.active_sessions(), {expected})

    def test_close_session_dot_closes_only_the_active_workspace(self) -> None:
        self.open(ALPHA, BETA)
        plain = self.os_window()["tabs"][0]["id"]
        remaining = [plain, *self.tabs_of(ALPHA)]

        self.close_active_workspace()

        self.assertEqual(self.tab_ids(), remaining)
        # kitty focuses the tab of no Workspace (SessionFacts 12); the rest stays reachable by name.
        self.assertEqual(self.active_tab()["id"], plain)
        self.open(ALPHA)
        self.assertEqual(self.active_sessions(), {ALPHA})

    def test_new_tab_with_cwd_and_a_cwd_split_join_the_active_workspace(self) -> None:
        self.open(ALPHA, BETA)

        self.kitty.action("new_tab_with_cwd")
        new_tab = self.active_tab()
        self.kitty.action("launch", "--location=vsplit", "--cwd=current")

        tab = self.active_tab()
        self.assertEqual(tab["id"], new_tab["id"])
        self.assertEqual(len(tab["windows"]), 2)
        self.assertEqual(tab_sessions(tab), {BETA})


def window_cwd(window: Window) -> str:
    """The window's working directory; `ls` sends it, the tree's Window type leaves it out."""
    return cast("str", cast("Mapping[str, object]", window)["cwd"])


class WorkspaceCreateTest(LiveWorkspaceTestCase):
    def window_ids(self) -> set[int]:
        return {window["id"] for tab in self.os_window()["tabs"] for window in tab["windows"]}

    def workspace_names(self) -> list[str]:
        """The Workspaces the Sidebar lists."""
        return [row.name for row in rows_in(self.kitty.workspaces, None)]

    def cd_plain_shell(self, directory: Path) -> None:
        """Move the plain tab's shell to `directory`, as the user would by typing `cd`."""
        type_text(self.kitty.address, f"cd {directory}\r")
        moved = wait_until(lambda: window_cwd(self.os_window()["tabs"][0]["windows"][0]) == str(directory))
        self.assertTrue(moved, f"the plain shell stayed out of {directory}")

    def open_create_overlay(self) -> int:
        """Launch the create overlay as `g c` does; its window id once it asks for a name."""
        before = self.window_ids()
        self.kitty.action("launch", "--type=overlay", "--cwd=current", str(CREATE_PROGRAM))
        overlay = poll(lambda: next(iter(self.window_ids() - before), None))
        assert overlay is not None, "no overlay opened"
        asked = wait_until(lambda: NAME_QUESTION.rstrip() in self.screen(overlay))
        self.assertTrue(asked, f"the overlay never asked for a name: {self.screen(overlay)!r}")
        return overlay

    def screen(self, window_id: int) -> str:
        return dock_text(self.kitty, window_id)

    def assertClosed(self, window_id: int) -> None:
        self.assertTrue(wait_until(lambda: window_id not in self.window_ids()), f"window {window_id} stayed open")

    def test_create_through_the_port_opens_one_tab_in_the_directory_as_the_active_workspace(self) -> None:
        self.open(ALPHA)

        self.kitty.workspaces.create(FRESH, str(self.kitty.recipes_dir))

        self.assertEqual(self.workspace_names(), [ALPHA, FRESH])
        self.assertEqual(self.active_workspace(), FRESH)
        self.assertEqual(self.tabs_of(FRESH), [self.active_tab()["id"]])
        (window,) = self.active_tab()["windows"]
        self.assertEqual(window_cwd(window), str(self.kitty.recipes_dir))

    def test_the_overlay_creates_the_named_workspace_in_the_directory_of_the_window_it_covers(self) -> None:
        self.cd_plain_shell(self.kitty.recipes_dir)
        overlay = self.open_create_overlay()

        type_text(self.kitty.address, "bad name\r")
        self.assertTrue(wait_until(lambda: "'bad name' is not a Workspace name" in self.screen(overlay)))
        type_text(self.kitty.address, f"{FRESH}\r")

        self.assertClosed(overlay)
        self.assertTrue(wait_until(lambda: self.active_workspace() == FRESH), self.workspace_names())
        (window,) = self.active_tab()["windows"]
        self.assertEqual(window_cwd(window), str(self.kitty.recipes_dir))

    def test_esc_in_the_overlay_creates_nothing(self) -> None:
        overlay = self.open_create_overlay()
        tab_ids = self.tab_ids()

        type_text(self.kitty.address, f"{FRESH}\x1b")

        self.assertClosed(overlay)
        self.assertEqual(settled(self.tab_ids), tab_ids)
        self.assertEqual(self.workspace_names(), [])

    def test_the_overlay_offers_to_switch_to_an_open_workspace_instead(self) -> None:
        self.open(ALPHA, BETA)
        tab_ids = self.tab_ids()
        overlay = self.open_create_overlay()

        type_text(self.kitty.address, f"{ALPHA}\r")
        self.assertTrue(wait_until(lambda: "Switch to it?" in self.screen(overlay)))
        type_text(self.kitty.address, "y\r")

        self.assertClosed(overlay)
        self.assertTrue(wait_until(lambda: self.active_workspace() == ALPHA))
        self.assertEqual(self.tab_ids(), tab_ids)


class WorkspaceRecipeSaveTest(LiveWorkspaceTestCase):
    def test_a_created_workspace_saved_through_the_port_reopens_from_its_recipe(self) -> None:
        self.open(ALPHA)
        self.kitty.workspaces.create(FRESH, str(self.kitty.config_dir))
        self.kitty.action("new_tab_with_cwd")
        self.assertEqual(len(self.tabs_of(FRESH)), 2)

        self.kitty.workspaces.save_recipe(FRESH, self.kitty.recipes_dir)

        self.assertTrue((self.kitty.recipes_dir / f"{FRESH}{RECIPE_SUFFIX}").is_file())
        self.close_active_workspace()
        self.open(FRESH)
        self.assertEqual(self.active_workspace(), FRESH)
        # Only its own windows were saved: alpha's tabs neither moved into it nor doubled.
        self.assertEqual(len(self.tabs_of(FRESH)), 2)
        self.assertEqual(len(self.tabs_of(ALPHA)), 2)

    def test_the_kitten_overwrites_the_active_workspaces_recipe_in_kittys_recipes_dir(self) -> None:
        self.open(ALPHA, BETA)
        self.kitty.action("new_tab_with_cwd")

        self.kitty.kitten(SAVE_RECIPE)

        self.close_active_workspace()
        self.open(BETA)
        self.assertEqual(len(self.tabs_of(BETA)), 3)

    def test_the_kitten_on_a_tab_of_no_workspace_shows_why_it_saves_nothing(self) -> None:
        (plain,) = self.os_window()["tabs"]
        before = {window["id"] for window in plain["windows"]}
        recipes = sorted(self.kitty.recipes_dir.iterdir())

        self.kitty.kitten(SAVE_RECIPE)

        def error_window() -> int | None:
            (tab,) = self.os_window()["tabs"]
            return next((window["id"] for window in tab["windows"] if window["id"] not in before), None)

        window_id = poll(error_window)
        assert window_id is not None, "no error window opened"
        self.assertTrue(wait_until(lambda: "No active Workspace" in dock_text(self.kitty, window_id)))
        self.assertEqual(sorted(self.kitty.recipes_dir.iterdir()), recipes)


class WorkspaceKittenNavigationTest(LiveWorkspaceTestCase):
    def test_next_previous_and_select_move_along_workspace_order(self) -> None:
        self.open(ALPHA, BETA, GAMMA)
        self.assertEqual([row.name for row in rows_in(self.kitty.workspaces, None)], [ALPHA, BETA, GAMMA])

        steps = (
            ((NEXT,), ALPHA),  # wraps from the last
            ((NEXT,), BETA),
            ((PREVIOUS,), ALPHA),
            ((PREVIOUS,), GAMMA),  # wraps from the first
            ((SELECT, "2"), BETA),
            ((SELECT, "4"), BETA),  # out of range: no-op
            ((SELECT, "0"), BETA),
            ((SELECT, "1"), ALPHA),
        )
        for subcommand, expected in steps:
            with self.subTest(subcommand=subcommand):
                self.kitty.kitten(*subcommand)
                self.assertEqual(self.active_workspace(), expected)
        self.assertEqual(len(self.os_window()["tabs"]), 6)


class SidebarPlacementTest(LiveWorkspaceTestCase):
    """The Sidebar dock as kitty places it: docking, survival, toggling and moving; its app is test_live_sidebar's."""

    def widths(self) -> set[int]:
        """The widths of every non-dock window of the OS window."""
        return {
            columns(window)
            for tab in self.os_window()["tabs"]
            for window in tab["windows"]
            if window["id"] not in dock_window_ids(tab)
        }

    def sidebar_in_active_tab(self) -> int:
        """The id of the only Sidebar, after checking it is docked to the active tab of the OS window."""
        (sidebar,) = self.kitty.workspaces.sidebar_window_ids()
        self.assertEqual(dock_window_ids(self.active_tab()), {sidebar})
        return sidebar

    def test_sidebar_toggle_docks_one_sidebar_that_outlives_switches_until_toggled_off(self) -> None:
        target = self.open_os_window()
        self.open(ALPHA, BETA)
        full_width = settled(self.widths)

        self.kitty.kitten(SIDEBAR_TOGGLE)

        sidebar = self.sidebar_in_active_tab()
        self.assertEqual(self.os_window()["id"], target)
        tab = self.active_tab()
        (dock,) = (group["dock"] for group in tab["groups"] if "dock" in group)
        self.assertEqual((dock["edge"], dock["focusable"]), ("left", False))
        window = next(window for window in tab["windows"] if window["id"] == sidebar)
        self.assertEqual(window["user_vars"], {SIDEBAR_VAR: "1", SESSION_SKIP_VAR: "1"})
        self.assertEqual(window["session_name"], "")
        self.assertFalse(window["is_active"], "the Sidebar took focus")
        self.assertTrue(
            wait_until(lambda: max(self.widths()) < min(full_width)),
            "the tabs did not make room for the Sidebar",
        )

        steps = {
            "new_tab": lambda: self.kitty.action("new_tab"),
            "next_tab": lambda: self.kitty.action("next_tab"),
            "switch to alpha": lambda: self.open(ALPHA),
            "goto_session -1": lambda: self.kitty.action("goto_session", "-1"),
            "close_session .": self.close_active_workspace,
        }
        for name, step in steps.items():
            with self.subTest(step=name):
                step()
                self.assertEqual(self.sidebar_in_active_tab(), sidebar)

        self.kitty.kitten(SIDEBAR_TOGGLE)

        self.assertSidebarGone()
        self.assertTrue(wait_until(lambda: self.widths() == full_width), "the tabs did not regain the Sidebar's width")

    def test_sidebar_toggle_in_an_os_window_without_the_sidebar_moves_it_there_and_then_hides_it(self) -> None:
        first = self.os_window()["id"]
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.sidebar_docked_in(first)
        second = self.open_os_window()

        self.kitty.kitten(SIDEBAR_TOGGLE)

        self.sidebar_docked_in(second)
        self.kitty.kitten(SIDEBAR_TOGGLE)
        self.assertSidebarGone()


if __name__ == "__main__":
    unittest.main()
