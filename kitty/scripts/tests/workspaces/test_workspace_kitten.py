"""Workspace kitten: how kitty calls it, which use case each subcommand runs, how it reports failures, and which code runs."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import cast
from unittest import mock

from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow
from kitty_workspaces import kitten_app
from kitty_workspaces.dock_focus import KittyInternalsChanged
from kitty_workspaces.fakes import (
    FakeBoss,
    FakeTabBar,
    FakeWorkspaces,
    boss_with_dock,
    dock_group,
    sidebar_window,
    snapshot,
)
from kitty_workspaces.kitten_command import (
    CLOSE,
    KITTEN_PATH,
    MOVE_TAB_BACKWARD,
    MOVE_TAB_FORWARD,
    NEXT,
    PREVIOUS,
    SAVE_RECIPE,
    SELECT,
    SIDEBAR_FOCUS,
    SIDEBAR_RELEASE,
    SIDEBAR_TOGGLE,
)
from kitty_workspaces.save import NoActiveWorkspace

SIDEBAR_ID = 7
OTHER_SIDEBAR_ID = 9
RECIPES_DIR = Path("/config/workspaces")
KITTEN = Path(KITTEN_PATH)


def run(
    subcommand: Sequence[str], workspaces: FakeWorkspaces, boss: FakeBoss, tab_bar: FakeTabBar | None = None
) -> None:
    """The kitten's `run`, in a kitty whose Workspace recipes live in RECIPES_DIR; `tab_bar` defaults to sh, a, b, c on b."""
    tabs = tab_bar or FakeTabBar({1: None, 2: "a", 3: "b", 4: "c"}, [1, 2, 3, 4], active=3, last_switched="b")
    kitten_app.run(subcommand, workspaces, boss, lambda: RECIPES_DIR, tabs)


def workspaces_on_b(*, sidebar: int | None = None, elsewhere: int | None = None) -> FakeWorkspaces:
    """kitty acting on an OS window on Workspace b of a, b, c; the Sidebar here, in another OS window, or hidden."""
    here = snapshot("a", "b", "c", active="b", sidebar=sidebar)
    os_windows = {None: here} | ({} if sidebar is None else {sidebar: here})
    if elsewhere is not None:
        os_windows[elsewhere] = snapshot("d", active="d", sidebar=elsewhere)
    sidebars = [window_id for window_id in (sidebar, elsewhere) if window_id is not None]
    return FakeWorkspaces(os_windows, sidebars=sidebars, docked_id=SIDEBAR_ID)


@dataclass
class KittenBoss(FakeBoss):
    """kitty's Boss as the kitten sees it: in-process remote control over `tree`, and its error window."""

    tree: list[OSWindow] = field(default_factory=list[OSWindow])
    errors: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    commands: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])
    """The remote-control commands run, `ls` aside."""

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        if args == ("ls",):
            return json.dumps(self.tree)
        self.commands.append(args)
        return None

    def show_error(self, title: str, msg: str) -> None:
        self.errors.append((title, msg))


HandleResult = Callable[[list[str], None, int, KittenBoss], None]


def load_kitten(path: Path) -> HandleResult:
    """The kitten's `handle_result` as kitty loads a kitten by path (kittens/runner.py `import_kitten_main_module`)."""
    namespace: dict[str, object] = {"__name__": "kitten"}
    sys.path.insert(0, str(path.parent))
    try:
        exec(compile(path.read_text(), str(path), "exec"), namespace)
    finally:
        sys.path.remove(str(path.parent))
    return cast("HandleResult", namespace["handle_result"])


def kitten_copy(directory: Path) -> Path:
    """A copy of the kitten, its loader and the code it loads in `directory`, to change on disk; the copy's path."""
    for package in ("kitty_workspaces", "kitty_remote"):
        shutil.copytree(KITTEN.parent / package, directory / package, ignore=shutil.ignore_patterns("__pycache__"))
    for module in ("kitten_loading.py", "text_cells.py"):
        shutil.copy2(KITTEN.parent / module, directory)
    return Path(shutil.copy2(KITTEN, directory))


def kitten_boss() -> KittenBoss:
    """kitty on Workspace a with the Sidebar docked in the focused OS window, whose dock internals have changed."""
    boss = boss_with_dock(SIDEBAR_ID)
    boss.window_id_map[SIDEBAR_ID].tab.windows.docks.clear()
    workspace_tab = tab(1, window(1, "a", active=True), active=True, docks=(sidebar_window(SIDEBAR_ID),))
    tree = [os_window(1, workspace_tab, focused=True)]
    return KittenBoss(boss.window_id_map, boss.active_window, tree=tree)


class KittyProtocolTest(unittest.TestCase):
    def test_is_a_no_ui_kitten(self) -> None:
        self.assertIs(getattr(load_kitten(KITTEN), "no_ui", False), True)


class RunTest(unittest.TestCase):
    def test_navigation_subcommands_switch_workspace(self) -> None:
        cases = (((NEXT,), "c"), ((PREVIOUS,), "a"), ((SELECT, "3"), "c"))
        for subcommand, expected in cases:
            with self.subTest(subcommand=subcommand):
                workspaces = workspaces_on_b()
                run(subcommand, workspaces, boss_with_dock(SIDEBAR_ID))
                self.assertEqual(workspaces.calls, [("switch_to", expected)])

    def test_sidebar_toggle_hides_the_sidebar_of_this_os_window(self) -> None:
        workspaces = workspaces_on_b(sidebar=SIDEBAR_ID)
        run([SIDEBAR_TOGGLE], workspaces, boss_with_dock(SIDEBAR_ID))
        self.assertEqual(workspaces.calls, [("close_window", SIDEBAR_ID)])

    def test_sidebar_focus_focuses_the_sidebar_of_this_os_window(self) -> None:
        workspaces = workspaces_on_b(sidebar=SIDEBAR_ID)
        boss = boss_with_dock(SIDEBAR_ID)
        run([SIDEBAR_FOCUS], workspaces, boss)
        self.assertIs(boss.active_window, boss.window_id_map[SIDEBAR_ID])
        self.assertEqual(workspaces.calls, [])

    def test_sidebar_focus_brings_a_hidden_or_distant_sidebar_here_first(self) -> None:
        for elsewhere in (None, OTHER_SIDEBAR_ID):
            with self.subTest(elsewhere=elsewhere):
                workspaces = workspaces_on_b(elsewhere=elsewhere)
                boss = boss_with_dock(SIDEBAR_ID)
                run([SIDEBAR_FOCUS], workspaces, boss)
                self.assertEqual(workspaces.calls[-1], ("dock_sidebar",))
                self.assertEqual(workspaces.sidebar_window_ids(), (SIDEBAR_ID,))
                self.assertIs(boss.active_window, boss.window_id_map[SIDEBAR_ID])

    def test_sidebar_release_hands_focus_back(self) -> None:
        workspaces = workspaces_on_b(sidebar=SIDEBAR_ID)
        boss = boss_with_dock(SIDEBAR_ID)
        run([SIDEBAR_FOCUS], workspaces, boss)
        run([SIDEBAR_RELEASE], workspaces, boss)
        self.assertFalse(dock_group(boss, SIDEBAR_ID).dock.focusable)

    def test_save_recipe_saves_the_active_workspace_in_kittys_recipes_dir(self) -> None:
        workspaces = workspaces_on_b()
        run([SAVE_RECIPE], workspaces, boss_with_dock(SIDEBAR_ID))
        self.assertEqual(workspaces.calls, [("save_recipe", "b", RECIPES_DIR)])

    def test_save_recipe_on_a_tab_of_no_workspace_says_there_is_nothing_to_save(self) -> None:
        workspaces = FakeWorkspaces({None: snapshot("a", None, active=None)})
        with self.assertRaisesRegex(NoActiveWorkspace, "No active Workspace"):
            run([SAVE_RECIPE], workspaces, boss_with_dock(SIDEBAR_ID))
        self.assertEqual(workspaces.calls, [])

    def test_close_closes_a_workspace_with_a_recipe_in_kittys_recipes_dir_at_once(self) -> None:
        workspaces = workspaces_on_b()
        workspaces.recipes.add(RECIPES_DIR / "b.kitty-session")
        run([CLOSE], workspaces, boss_with_dock(SIDEBAR_ID))
        self.assertEqual(workspaces.calls, [("close", "b")])

    def test_close_asks_first_on_an_ad_hoc_workspace(self) -> None:
        workspaces = workspaces_on_b()
        run([CLOSE], workspaces, boss_with_dock(SIDEBAR_ID))
        self.assertEqual(workspaces.calls, [("ask_to_close", "b", RECIPES_DIR)])

    def test_tab_moves_move_the_active_tab_without_changing_workspace_order(self) -> None:
        # On a, the tab bar shows [a | sh]; kitty's own move forward would carry a past b and c.
        for subcommand, order in (([MOVE_TAB_FORWARD], [4, 1, 2, 3]), ([MOVE_TAB_BACKWARD], [4, 1, 2, 3])):
            with self.subTest(subcommand=subcommand):
                tab_bar = FakeTabBar({1: "a", 2: "b", 3: "c", 4: None}, [1, 2, 3, 4], active=1, last_switched="a")
                run(subcommand, workspaces_on_b(), boss_with_dock(SIDEBAR_ID), tab_bar)
                self.assertEqual((tab_bar.order, tab_bar.active), (order, 1))

    def test_rejects_unknown_or_malformed_subcommands_with_the_usage(self) -> None:
        cases = (
            (),
            ("jump",),
            (SELECT,),
            (SELECT, "x"),
            (SELECT, "-1"),
            (NEXT, "extra"),
            (SAVE_RECIPE, "b"),
            (CLOSE, "b"),
        )
        for subcommand in cases:
            with self.subTest(subcommand=subcommand), self.assertRaisesRegex(ValueError, "usage: "):
                run(subcommand, workspaces_on_b(), boss_with_dock(SIDEBAR_ID))


class MainTest(unittest.TestCase):
    def test_failures_show_in_kittys_error_window(self) -> None:
        boss = kitten_boss()
        with contextlib.redirect_stderr(io.StringIO()):
            for subcommand in (["jump"], [SIDEBAR_FOCUS]):
                kitten_app.main(subcommand, boss)
        self.assertEqual([title for title, _ in boss.errors], ["Workspace kitten"] * 2)
        self.assertIn("usage: ", boss.errors[0][1])
        self.assertIn("dock internals changed", boss.errors[1][1])

    def test_a_failed_release_raises_back_to_the_sidebar(self) -> None:
        boss = kitten_boss()
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(KittyInternalsChanged):
            kitten_app.main([SIDEBAR_RELEASE], boss)
        self.assertEqual(boss.errors, [])


class CodeOnDiskTest(unittest.TestCase):
    """The kitten runs the code on disk, whatever modules the kitty running it imported before."""

    def setUp(self) -> None:
        self.enterContext(mock.patch.dict(sys.modules))
        # kitty imports the loader beside the kitten it runs first; each test's kitty runs its own.
        sys.modules.pop("kitten_loading", None)

    def scratch(self) -> Path:
        return Path(self.enterContext(tempfile.TemporaryDirectory(prefix="ws-kitten-")))

    def test_a_kitty_holding_stale_modules_saves_the_recipe_with_the_code_on_disk(self) -> None:
        # As imported by a watcher before SAVE_RECIPE existed.
        sys.modules["kitty_workspaces.kitten_command"] = ModuleType("kitty_workspaces.kitten_command")
        kitty_constants = ModuleType("kitty.constants")
        vars(kitty_constants)["config_dir"] = "/config"
        sys.modules["kitty.constants"] = kitty_constants
        boss = kitten_boss()

        load_kitten(KITTEN)([KITTEN.name, SAVE_RECIPE], None, 1, boss)

        self.assertEqual(boss.errors, [])
        ((command, action),) = boss.commands
        self.assertEqual(command, "action")
        self.assertTrue(action.startswith("save_as_session "), action)
        self.assertIn(str(RECIPES_DIR / "a.kitty-session"), action)

    def test_a_change_on_disk_reaches_the_next_run(self) -> None:
        kitten = kitten_copy(self.scratch())
        handle_result = load_kitten(kitten)
        boss = kitten_boss()
        kitten_command = kitten.parent / "kitty_workspaces" / "kitten_command.py"

        handle_result([kitten.name, "jump"], None, 1, boss)
        kitten_command.write_text(kitten_command.read_text().replace('NEXT: Final = "next"', 'NEXT: Final = "forward"'))
        handle_result([kitten.name, "jump"], None, 1, boss)

        (_, before), (_, after) = boss.errors
        self.assertIn("usage: workspace_kitten.py next |", before)
        self.assertIn("usage: workspace_kitten.py forward |", after)

    def test_code_failing_to_load_shows_in_kittys_error_window_until_fixed(self) -> None:
        kitten = kitten_copy(self.scratch())
        handle_result = load_kitten(kitten)
        boss = kitten_boss()
        kitten_command = kitten.parent / "kitty_workspaces" / "kitten_command.py"
        source = kitten_command.read_text()

        kitten_command.write_text(source + "SAVE_RECIPE: Final =\n")
        handle_result([kitten.name, "jump"], None, 1, boss)
        kitten_command.write_text(source)
        handle_result([kitten.name, "jump"], None, 1, boss)

        (broken_title, broken), (fixed_title, fixed) = boss.errors
        self.assertEqual(broken_title, "Workspace kitten failed to load")
        self.assertIn("SyntaxError", broken)
        self.assertEqual(fixed_title, "Workspace kitten")
        self.assertIn("usage: ", fixed)


if __name__ == "__main__":
    unittest.main()
