"""The `+` on an Ad-hoc Workspace: the recipe names kitty keeps, the pushed rows, the Sidebar's own reads and the view."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

from kitty_workspaces.domain import WorkspaceRow, ad_hoc_marked
from kitty_workspaces.fakes import FakeWorkspaces, snapshot, unused_kitty_pid
from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.nudge import RowReceiver
from kitty_workspaces.recipe_files import kitty_config_dir, recipe_names, sidebar_recipes_dir
from kitty_workspaces.row_codec import RowMessageError, decode_rows, encode_rows
from kitty_workspaces.sidebar import Sidebar
from kitty_workspaces.sidebar_push import RowPasses, SidebarRows
from kitty_workspaces.sidebar_view import AD_HOC_MARKER, LineStyle, Mark, MarkStyle, render
from kitty_workspaces.snapshot_fakes import (
    FakeKittyBoss,
    FakeMainLoop,
    dock_sidebar,
    kitty_boss,
    kitty_tab,
    no_repos,
)
from kitty_workspaces.terminal import screen_frame
from kitty_workspaces_agents import AgentTable
from kitty_workspaces_recipes import RecipeNames, recipes_changed
from test_terminal import strip_sgr, unmarked
from text_cells import cell_width

UID = os.getuid()
SIDEBAR_ID = 99


def row(index: int, name: str, tab_count: int = 1, *, active: bool = False, ad_hoc: bool = False) -> WorkspaceRow:
    return WorkspaceRow(name, index, active, tab_count, ad_hoc)


class FakeRecipesDir:
    """A recipes directory in memory, counting its listings; listing raises OSError while `unreadable`."""

    def __init__(self, *names: str) -> None:
        self.names = set(names)
        self.listings = 0
        self.unreadable = False

    def list(self) -> frozenset[str]:
        self.listings += 1
        if self.unreadable:
            raise PermissionError(13, "Permission denied")
        return frozenset(self.names)


class CodecTest(unittest.TestCase):
    def test_the_ad_hoc_flag_round_trips_with_the_active_flag(self) -> None:
        sent = (
            row(1, "alpha", 2),
            row(2, "scratch-api", 3, active=True, ad_hoc=True),
            row(3, "beta", active=True),
            row(4, "notes", ad_hoc=True),
        )
        self.assertEqual(decode_rows(encode_rows(sent)), sent)

    def test_a_message_of_the_version_before_the_flag_is_refused(self) -> None:
        with self.assertRaises(RowMessageError):
            decode_rows(bytes((1, 1, 0x01, 0, 1, 5)) + b"alpha")


class ViewTest(unittest.TestCase):
    def texts(self, rows: list[WorkspaceRow], width: int) -> list[str]:
        return [line.text for line in render(rows, width=width, height=10, selected=None).lines[1:]]

    def test_the_marker_follows_the_number_and_names_stay_aligned(self) -> None:
        rows = [row(1, "alpha", 2), row(2, "scratch-api", 3, active=True, ad_hoc=True)]
        self.assertEqual(self.texts(rows, 16), [" 1 alpha       2", "▸2+scratch-api 3"])

    def test_every_width_keeps_the_line_exact_and_number_and_tab_count_visible(self) -> None:
        rows = [row(9, "scratch-api", 12, active=True, ad_hoc=True)]
        cases = {
            30: "▸9+scratch-api              12",
            12: "▸9+scrat… 12",
            7: "▸9+… 12",
            6: "▸9+12 ",
            5: "▸9+12",
            4: "▸9+…",
            2: "▸…",
            1: "…",
        }
        for width, text in cases.items():
            with self.subTest(width=width):
                (line,) = render(rows, width=width, height=2, selected=None).lines[1:]
                self.assertEqual(line.text, text)
                self.assertEqual(cell_width(line.text), width)

    def test_the_marker_is_located_for_the_terminal_only_while_it_is_on_screen(self) -> None:
        rows = [row(1, "scratch", ad_hoc=True), row(2, "alpha")]
        for width, expected in ((20, 2), (4, 2), (3, None), (2, None)):
            with self.subTest(width=width):
                ad_hoc_line, recipe_line = render(rows, width=width, height=3, selected=None).lines[1:]
                marks = () if expected is None else (Mark(expected, expected + 1, MarkStyle.AD_HOC),)
                self.assertEqual(ad_hoc_line.marks, marks)
                if expected is not None:
                    self.assertEqual(ad_hoc_line.text[expected], AD_HOC_MARKER)
                self.assertEqual(recipe_line.marks, ())

    def test_active_and_selected_styles_are_those_of_rows_with_a_recipe(self) -> None:
        marked = [row(1, "a", active=True, ad_hoc=True), row(2, "b", ad_hoc=True), row(3, "c")]
        plain = [row(1, "a", active=True), row(2, "b"), row(3, "c")]
        for selected in (None, 1, 2, 3):
            with self.subTest(selected=selected):
                styles = [
                    [line.style for line in render(rows, width=12, height=10, selected=selected).lines]
                    for rows in (marked, plain)
                ]
                self.assertEqual(styles[0], styles[1])
        styles = [line.style for line in render(marked, width=12, height=10, selected=2).lines]
        self.assertEqual(styles, [LineStyle.HEADER, LineStyle.ACTIVE_ROW, LineStyle.SELECTED_ROW, LineStyle.ROW])


class TerminalTest(unittest.TestCase):
    def test_the_marker_is_drawn_faint_and_the_line_style_resumes_after_it(self) -> None:
        view = render([row(1, "scratch", 2, active=True, ad_hoc=True)], width=12, height=2, selected=None)
        frame = screen_frame(view).decode()
        self.assertIn("\x1b[2;1H\x1b[1;34m▸1\x1b[22;2m+\x1b[0;1;34mscratch 2\x1b[0m", frame)

    def test_the_marker_changes_only_styles_in_the_frame(self) -> None:
        rows = [row(1, "scratch", ad_hoc=True), row(2, "alpha", active=True)]
        view = render(rows, width=12, height=3, selected=1)
        plain = unmarked(view)
        self.assertNotEqual(screen_frame(view), screen_frame(plain))
        self.assertEqual(strip_sgr(screen_frame(view).decode()), strip_sgr(screen_frame(plain).decode()))


class RecipeNamesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.recipes = FakeRecipesDir("alpha")
        self.pushes = 0
        self.names = RecipeNames()

    def push(self) -> None:
        self.pushes += 1

    def started(self) -> RecipeNames:
        self.names.start(self.recipes.list, self.push)
        return self.names

    def test_before_it_starts_nothing_is_known_and_a_saved_recipe_does_nothing(self) -> None:
        self.assertIsNone(self.names.recipe_names(frozenset({"alpha"})))
        self.names.recipes_changed()
        recipes_changed()  # the kitten's call outside kitty, where the watcher never started the store
        self.assertEqual((self.recipes.listings, self.pushes), (0, 0))

    def test_lists_once_at_start_and_not_again_for_the_names_it_has_seen(self) -> None:
        names = self.started()
        self.assertEqual(self.recipes.listings, 1)
        for open_names in ({"alpha", "scratch"}, {"alpha", "scratch"}, {"scratch"}, {"scratch"}):
            self.assertEqual(names.recipe_names(frozenset(open_names)), {"alpha"})
        self.assertEqual(self.recipes.listings, 2)  # "scratch" was new once

    def test_a_name_new_since_the_row_step_before_lists_again(self) -> None:
        names = self.started()
        names.recipe_names(frozenset({"alpha"}))
        self.recipes.names.add("beta")
        self.assertEqual(names.recipe_names(frozenset({"alpha", "beta"})), {"alpha", "beta"})

    def test_a_workspace_closed_then_opened_from_its_new_recipe_lists_again(self) -> None:
        names = self.started()
        self.assertEqual(names.recipe_names(frozenset({"alpha", "scratch"})), {"alpha"})
        names.recipe_names(frozenset({"alpha"}))
        self.recipes.names.add("scratch")  # saved where kitty could not tell
        self.assertEqual(names.recipe_names(frozenset({"alpha", "scratch"})), {"alpha", "scratch"})

    def test_a_saved_recipe_pushes_at_once_and_the_push_lists_again(self) -> None:
        names = self.started()
        names.recipe_names(frozenset({"alpha", "scratch"}))
        self.recipes.names.add("scratch")
        names.recipes_changed()
        self.assertEqual(self.pushes, 1)
        self.assertEqual(names.recipe_names(frozenset({"alpha", "scratch"})), {"alpha", "scratch"})
        self.assertEqual(self.recipes.listings, 3)
        names.recipe_names(frozenset({"alpha", "scratch"}))
        self.assertEqual(self.recipes.listings, 3)

    def test_a_directory_that_cannot_be_listed_leaves_nothing_known_until_it_can(self) -> None:
        self.recipes.unreadable = True
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            names = self.started()
            self.assertIsNone(names.recipe_names(frozenset({"alpha"})))
        self.assertEqual(stderr.getvalue().count("PermissionError: [Errno 13]"), 2)
        self.recipes.unreadable = False
        self.assertEqual(names.recipe_names(frozenset({"alpha", "scratch"})), {"alpha"})


def sidebar_kitty() -> FakeKittyBoss:
    """kitty with alpha (2 tabs, active) and scratch-api (1 tab), the Sidebar docked in its one OS window."""
    boss = kitty_boss([kitty_tab(1, "alpha", 1), kitty_tab(2, "alpha", 2), kitty_tab(3, "scratch-api", 3)])
    dock_sidebar(boss.os_window_map[1], SIDEBAR_ID)
    return boss


class RowStepTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty_pid = unused_kitty_pid()
        self.receiver = RowReceiver(UID, self.kitty_pid)
        self.addCleanup(self.receiver.close)
        self.recipes = FakeRecipesDir("alpha")
        self.loop = FakeMainLoop()
        self.names = RecipeNames()
        reader = KittyObjectReader(sidebar_kitty())
        rows = SidebarRows(UID, self.kitty_pid, self.names, no_repos(), AgentTable())
        self.passes = RowPasses(reader, lambda: reader, rows, self.loop.arm, self.loop.clock)
        self.names.start(self.recipes.list, self.passes.recipe_saved)  # as sidebar_push.start_rows wires it

    def pushed(self) -> tuple[WorkspaceRow, ...] | None:
        message = self.receiver.drain()
        return None if message is None else decode_rows(message)

    def test_pushed_rows_mark_the_workspaces_without_a_recipe(self) -> None:
        self.passes.burst.changed()
        self.loop.advance(1.0)
        self.assertEqual(self.pushed(), (row(1, "alpha", 2, active=True), row(2, "scratch-api", ad_hoc=True)))

    def test_saving_a_recipe_pushes_the_rows_without_the_marker_at_once(self) -> None:
        self.passes.run_pass()
        self.pushed()
        self.recipes.names.add("scratch-api")
        self.names.recipes_changed()
        self.assertEqual(self.pushed(), (row(1, "alpha", 2, active=True), row(2, "scratch-api")))
        self.assertEqual(self.loop.timers, [])

    def test_a_failing_push_from_a_saved_recipe_is_printed_not_raised(self) -> None:
        stderr = io.StringIO()
        failure = OSError(24, "Too many open files")
        with mock.patch("kitty_workspaces.sidebar_push.send_rows", side_effect=failure), redirect_stderr(stderr):
            self.names.recipes_changed()
        self.assertIn("Too many open files", stderr.getvalue())


class SidebarReadTest(unittest.TestCase):
    def sidebar(self, list_recipes: Callable[[], frozenset[str]]) -> Sidebar:
        workspaces = FakeWorkspaces({SIDEBAR_ID: snapshot("alpha", "scratch", active="scratch", sidebar=SIDEBAR_ID)})
        sidebar = Sidebar(workspaces, SIDEBAR_ID, transient_errors=(), recipe_names=list_recipes)
        sidebar.start()
        return sidebar

    def shown(self, sidebar: Sidebar) -> list[WorkspaceRow | None]:
        return list(sidebar.view(20, 5).line_rows[1:])

    def test_the_start_up_read_marks_the_workspaces_without_a_recipe(self) -> None:
        recipes = FakeRecipesDir("alpha")
        sidebar = self.sidebar(recipes.list)
        self.assertEqual(self.shown(sidebar), [row(1, "alpha"), row(2, "scratch", active=True, ad_hoc=True)])
        sidebar.refresh()
        self.assertEqual(recipes.listings, 2)

    def test_a_recipes_directory_that_cannot_be_listed_marks_nothing(self) -> None:
        recipes = FakeRecipesDir("alpha")
        recipes.unreadable = True
        self.assertEqual(self.shown(self.sidebar(recipes.list)), [row(1, "alpha"), row(2, "scratch", active=True)])

    def test_rows_are_marked_only_when_the_recipes_are_known(self) -> None:
        rows = (row(1, "alpha"), row(2, "scratch"))
        self.assertEqual(ad_hoc_marked(rows, None), rows)
        self.assertEqual(ad_hoc_marked(rows, {"scratch"}), (row(1, "alpha", ad_hoc=True), row(2, "scratch")))


class RecipeFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_lists_the_stems_of_recipe_files_only(self) -> None:
        recipes = self.dir / "workspaces"
        recipes.mkdir()
        for name in ("alpha.kitty-session", "beta proj.kitty-session", "notes.txt", ".kitty-session"):
            (recipes / name).write_text("")
        (recipes / "dir.kitty-session").mkdir()
        (recipes / "linked.kitty-session").symlink_to(recipes / "alpha.kitty-session")
        self.assertEqual(recipe_names(recipes), {"alpha", "beta proj", "linked"})

    def test_a_missing_directory_has_no_recipes(self) -> None:
        self.assertEqual(recipe_names(self.dir / "workspaces"), frozenset())

    def test_finds_kittys_config_dir_as_kitty_does(self) -> None:
        home, xdg, system = self.dir / "home", self.dir / "xdg", self.dir / "etc"
        for config in (home / ".config" / "kitty", xdg / "kitty", system / "kitty"):
            config.mkdir(parents=True)
        self.enterContext(mock.patch.dict(os.environ, {"HOME": str(home)}))
        dirs = f"{self.dir / 'none'}{os.pathsep}{system}"
        cases: dict[str, tuple[dict[str, str], Path, list[Path]]] = {
            "explicit": ({"KITTY_CONFIG_DIRECTORY": "~/conf", "XDG_CONFIG_HOME": str(xdg)}, home / "conf", []),
            "XDG_CONFIG_HOME first": ({"XDG_CONFIG_HOME": str(xdg)}, xdg / "kitty", [xdg, home / ".config"]),
            "~/.config next": ({"XDG_CONFIG_HOME": str(xdg)}, home / ".config" / "kitty", [home / ".config"]),
            "XDG_CONFIG_DIRS last": ({"XDG_CONFIG_DIRS": dirs}, system / "kitty", [system]),
            "no kitty.conf anywhere": ({"XDG_CONFIG_HOME": str(xdg)}, xdg / "kitty", []),
            "none at all": ({}, home / ".config" / "kitty", []),
        }
        for name, (environ, expected, configured) in cases.items():
            with self.subTest(name):
                for config in (home / ".config", xdg, system):
                    (config / "kitty" / "kitty.conf").unlink(missing_ok=True)
                for config in configured:
                    (config / "kitty" / "kitty.conf").write_text("")
                self.assertEqual(kitty_config_dir(environ), expected)
        self.assertEqual(sidebar_recipes_dir({"KITTY_CONFIG_DIRECTORY": str(xdg)}), xdg / "workspaces")


if __name__ == "__main__":
    unittest.main()
