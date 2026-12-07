"""Close use case (`g x`): closing at once, asking first on an Ad-hoc Workspace, and the actions kitty is sent."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from kitty_workspaces import close_app
from kitty_workspaces.adapter import CLOSE_PROGRAM, KittyWorkspaces
from kitty_workspaces.close import ask_and_close, close_active
from kitty_workspaces.fakes import FakePrompt, FakeWorkspaces, snapshot
from test_adapter import NAMES, FakeTransport, kitty_split

RECIPES_DIR = Path("/config/workspaces")
RECIPE = RECIPES_DIR / "proj.kitty-session"


def workspaces_on(active: str | None, *, recipes: set[Path] | None = None) -> FakeWorkspaces:
    """kitty acting on an OS window whose active tab is of Workspace `active` (None: of no Workspace)."""
    return FakeWorkspaces({None: snapshot("other", active, active=active)}, recipes=recipes or set())


class CloseActiveTest(unittest.TestCase):
    def test_a_workspace_with_a_recipe_closes_at_once(self) -> None:
        workspaces = workspaces_on("proj", recipes={RECIPE})
        close_active(workspaces, RECIPES_DIR)
        self.assertEqual(workspaces.calls, [("close", "proj")])

    def test_an_ad_hoc_workspace_opens_the_close_prompt_instead(self) -> None:
        workspaces = workspaces_on("proj", recipes={RECIPES_DIR / "other.kitty-session", Path("/x/proj.kitty-session")})
        close_active(workspaces, RECIPES_DIR)
        self.assertEqual(workspaces.calls, [("ask_to_close", "proj", RECIPES_DIR)])

    def test_a_tab_of_no_workspace_gets_kittys_own_close_session_dot(self) -> None:
        workspaces = workspaces_on(None)
        close_active(workspaces, RECIPES_DIR)
        self.assertEqual(workspaces.calls, [("close", None)])

    def test_no_os_window_gets_kittys_own_close_session_dot(self) -> None:
        workspaces = FakeWorkspaces({})
        close_active(workspaces, RECIPES_DIR)
        self.assertEqual(workspaces.calls, [("close", None)])


class AskAndCloseTest(unittest.TestCase):
    def answer(self, answer: str | None) -> tuple[FakeWorkspaces, FakePrompt]:
        workspaces = workspaces_on("proj")
        prompt = FakePrompt([answer])
        ask_and_close(workspaces, prompt, "proj", RECIPES_DIR)
        return workspaces, prompt

    def test_asks_once_naming_the_workspace(self) -> None:
        _, prompt = self.answer("")
        self.assertEqual(prompt.said, ["Close Ad-hoc Workspace proj: save recipe first? [y/N/Esc] "])

    def test_yes_saves_the_recipe_then_closes(self) -> None:
        for reply in ("y", " Yes "):
            with self.subTest(reply=reply):
                workspaces, _ = self.answer(reply)
                self.assertEqual(workspaces.calls, [("save_recipe", "proj", RECIPES_DIR), ("close", "proj")])
                self.assertTrue(workspaces.has_recipe("proj", RECIPES_DIR))

    def test_no_or_enter_closes_without_saving(self) -> None:
        for reply in ("n", "N", "", "  ", "nope"):
            with self.subTest(reply=reply):
                workspaces, _ = self.answer(reply)
                self.assertEqual(workspaces.calls, [("close", "proj")])
                self.assertFalse(workspaces.has_recipe("proj", RECIPES_DIR))

    def test_esc_does_nothing(self) -> None:
        workspaces, _ = self.answer(None)
        self.assertEqual(workspaces.calls, [])


class AdapterTest(unittest.TestCase):
    def test_closes_exactly_the_named_session(self) -> None:
        # kitty expands a leading `~` in every action argument; no name `g c` accepts has one.
        for name in (name for name in NAMES if not name.startswith("~")):
            with self.subTest(name=name):
                transport = FakeTransport()
                KittyWorkspaces(transport).close(name)
                (action,) = transport.actions
                self.assertEqual(kitty_split(action), ["close_session", name])

    def test_none_closes_the_active_windows_session(self) -> None:
        transport = FakeTransport()
        KittyWorkspaces(transport).close(None)
        self.assertEqual(transport.actions, ["close_session ."])

    def test_the_close_prompt_is_an_overlay_outside_any_session(self) -> None:
        recipes_dir = Path("/home/user/my $config/workspaces")
        transport = FakeTransport()
        KittyWorkspaces(transport).ask_to_close("beta proj", recipes_dir)
        (action,) = transport.actions
        self.assertEqual(
            kitty_split(action),
            ["launch", "--type=overlay", "--add-to-session=!", CLOSE_PROGRAM, str(recipes_dir), "beta proj"],
        )
        self.assertTrue(os.access(CLOSE_PROGRAM, os.X_OK), f"{CLOSE_PROGRAM} is not executable")

    def test_has_recipe_reads_the_recipes_dir(self) -> None:
        recipes_dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (recipes_dir / "proj.kitty-session").write_text("launch\n")
        (recipes_dir / "dir.kitty-session").mkdir()
        workspaces = KittyWorkspaces(FakeTransport())
        self.assertTrue(workspaces.has_recipe("proj", recipes_dir))
        self.assertFalse(workspaces.has_recipe("other", recipes_dir))
        self.assertFalse(workspaces.has_recipe("dir", recipes_dir))


class CloseAppTest(unittest.TestCase):
    def test_wrong_arguments_print_the_usage(self) -> None:
        for args in ((), ("/config/workspaces",), ("/config/workspaces", "a", "b")):
            with self.subTest(args=args), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(close_app.main(args), 2)
                self.assertIn("usage: workspace_close.py <recipes dir> <Workspace name>", out.getvalue())


if __name__ == "__main__":
    unittest.main()
