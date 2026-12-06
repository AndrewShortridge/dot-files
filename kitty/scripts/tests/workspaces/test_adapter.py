"""Workspaces adapter: what kitty reads back from the actions it sends, and the tree it reads Workspaces from."""

from __future__ import annotations

import os
import re
import shlex
import unittest
from dataclasses import dataclass, field
from pathlib import Path

from kitty_remote.client import action_string
from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow
from kitty_workspaces.adapter import RECIPES_DIR, KittyWorkspaces
from kitty_workspaces.domain import OSWindowSnapshot, TabSnapshot
from kitty_workspaces.fakes import sidebar_window
from kitty_workspaces.kitten_command import KITTEN_PATH, SIDEBAR_RELEASE

SCRIPTS = Path(__file__).resolve().parents[2]
# kitty's config dir: this repo, which has directories a bare Workspace name could hit (`scripts`).
CONFIG_DIR = str(SCRIPTS.parent)
SESSION_EXTENSIONS = ("session", "kitty-session", "kitty_session")
SIDEBAR_ID = 9
ENV = {"HOME": "/home/user", "USER": "user"}
# Workspace names that each trip one of kitty's readings: shell quoting, $VAR, ~, options, directories, regex.
NAMES = (
    "alpha",
    "beta proj",
    "it's",
    'say "hi"',
    "$HOME proj",
    "${USER}",
    "cost $$5",
    "~",
    "~user",
    "-1",
    "--help",
    "scripts",
    "notes.session",
    "a\\b",
    "a.b",
    "(x)|y",
    "^x$",
)
SEARCH_ESCAPES = tuple(("\\" + char, chr(index + 1)) for index, char in enumerate('\\"()'))
"""kitty/search_query_parser.py `replacements`: the backslash escapes a search expression may hold."""


@dataclass
class FakeTransport:
    """A kitty answering `ls` with `tree`; records each action as the string kitty parses."""

    tree: list[OSWindow] = field(default_factory=list[OSWindow])
    actions: list[str] = field(default_factory=list[str])
    closed: list[int] = field(default_factory=list[int])

    def ls(self) -> list[OSWindow]:
        return self.tree

    def action(self, name: str, *args: str) -> None:
        self.actions.append(action_string(name, *args))

    def close_window(self, window_id: int) -> None:
        self.closed.append(window_id)


def expandvars(value: str, env: dict[str, str]) -> str:
    """kitty/utils.py `expandvars`: $VAR and ${VAR}, `$$` for a literal `$`."""
    if "$" not in value:
        return value
    return re.sub(
        r"\$(?:(\w+)|\{([^}]+)\})",
        lambda m: env.get(m.group(1) or m.group(2), m.group()),
        value.replace("$$", "\0"),
    ).replace("\0", "$")


def kitty_split(action: str) -> list[str]:
    """How kitty 0.51.1 splits a mappable action: conf/utils.py `to_cmdline` (split, expanduser, expandvars)."""
    return [expandvars(os.path.expanduser(arg), ENV) for arg in shlex.split(action)]


def session_path_kitty_resolves(action: str) -> str:
    """The session file kitty resolves on the action string `goto_session <argument>`.

    session.py `goto_session` (options, `-N`, directory picker) and `resolve_session_arg_path`.
    """
    name, *args = kitty_split(action)
    assert name == "goto_session" and len(args) == 1, args
    assert not args[0].startswith("-"), f"read as an option or as goto_session -N: {args[0]!r}"
    path = os.path.abspath(os.path.join(CONFIG_DIR, os.path.expanduser(args[0])))
    assert not os.path.isdir(path), f"opens the session picker in {path}"
    return path


def session_name(path: str) -> str:
    """session.py `session_arg_to_name`: the session a session file opens or switches to."""
    stem = os.path.basename(path)
    return stem.rpartition(".")[0] if stem.rpartition(".")[2] in SESSION_EXTENSIONS else stem


def session_pattern(expression: str) -> str:
    """The regular expression kitty's search parser takes from the one search term `session:"<pattern>"`.

    search_query_parser.py `Parser.tokenize` and `base_token`: escapes are set
    aside, the quoted word ends at the first unescaped `"`, then escapes are undone.
    """
    for escaped, placeholder in SEARCH_ESCAPES:
        expression = expression.replace(escaped, placeholder)
    term = re.match(r'session:"(.*?)(?<!\\)"', expression, re.DOTALL)
    assert term is not None and term.end() == len(expression), f"not one session term: {expression!r}"
    pattern = str(term.group(1))
    for escaped, placeholder in SEARCH_ESCAPES:
        pattern = pattern.replace(placeholder, escaped[1:])
    return pattern


class SwitchToTest(unittest.TestCase):
    def test_kitty_switches_to_exactly_the_named_workspace_or_opens_its_recipe(self) -> None:
        for name in NAMES:
            with self.subTest(name=name):
                transport = FakeTransport()
                KittyWorkspaces(transport).switch_to(name)
                (action,) = transport.actions
                path = session_path_kitty_resolves(action)
                self.assertEqual(session_name(path), name)
                self.assertEqual(path, os.path.join(CONFIG_DIR, RECIPES_DIR, f"{name}.kitty-session"))


class CreateTest(unittest.TestCase):
    def test_launches_a_tab_in_the_directory_added_to_the_new_session_then_switches_to_it(self) -> None:
        cwd = "/home/user/my $proj"
        for name in ("proj", "my-proj_2.0"):
            with self.subTest(name=name):
                transport = FakeTransport()
                KittyWorkspaces(transport).create(name, cwd)
                launch, switch = transport.actions
                self.assertEqual(
                    kitty_split(launch), ["launch", "--type=tab", f"--cwd={cwd}", f"--add-to-session={name}"]
                )
                self.assertEqual(session_name(session_path_kitty_resolves(switch)), name)


class SaveRecipeTest(unittest.TestCase):
    def test_saves_only_the_named_workspaces_windows_to_its_recipe_file(self) -> None:
        recipes_dir = Path("/home/user/my $config/workspaces")
        for name in NAMES:
            with self.subTest(name=name):
                transport = FakeTransport()
                KittyWorkspaces(transport).save_recipe(name, recipes_dir)
                (action,) = transport.actions
                command, save_only, match, path = kitty_split(action)
                self.assertEqual((command, save_only), ("save_as_session", "--save-only"))
                self.assertEqual(path, f"{recipes_dir}/{name}.kitty-session")
                option, _, expression = match.partition("=")
                self.assertEqual(option, "--match")
                pattern = re.compile(session_pattern(expression))
                # Window.matches: `pat.search(created_in_session_name)`.
                self.assertIsNotNone(pattern.search(name))
                for other in ("", f"{name}x", f"x{name}", f"{name}\n", name.replace(".", "X")):
                    if other != name:
                        self.assertIsNone(pattern.search(other), other)


class OSWindowTest(unittest.TestCase):
    def test_reads_the_os_window_holding_the_window_with_its_sidebar(self) -> None:
        tree = [
            os_window(1, tab(1, window(1, "a", active=True), active=True), focused=True),
            os_window(2, tab(2, window(2, "b", active=True), active=True, docks=(sidebar_window(SIDEBAR_ID),))),
        ]
        workspaces = KittyWorkspaces(FakeTransport(tree))
        self.assertEqual(workspaces.os_window(None), OSWindowSnapshot((TabSnapshot("a"),), "a"))
        self.assertEqual(workspaces.os_window(SIDEBAR_ID), OSWindowSnapshot((TabSnapshot("b"),), "b", SIDEBAR_ID))
        self.assertEqual(workspaces.sidebar_window_ids(), (SIDEBAR_ID,))


class SidebarTest(unittest.TestCase):
    def test_docks_the_sidebar_program_as_a_skip_focus_dock_outside_any_session(self) -> None:
        transport = FakeTransport()
        KittyWorkspaces(transport).dock_sidebar()
        (action,) = transport.actions
        self.assertEqual(
            shlex.split(action),
            [
                "launch",
                "--type=os-window-dock",
                "--dock-edge=left",
                "--dock-size=24",
                "--dock-skip-focus",
                "--var=kitty_sidebar=1",
                "--var=ksession_skip=1",
                str(SCRIPTS / "sidebar.py"),
            ],
        )

    def test_the_docked_sidebar_is_found_by_its_user_var(self) -> None:
        tree = [os_window(1, tab(1, window(1), docks=(window(SIDEBAR_ID, user_vars={"kitty_sidebar": "1"}),)))]
        self.assertEqual(KittyWorkspaces(FakeTransport(tree)).sidebar_window_ids(), (SIDEBAR_ID,))

    def test_a_window_with_another_value_of_the_var_is_not_a_sidebar(self) -> None:
        tree = [os_window(1, tab(1, window(1, user_vars={"kitty_sidebar": "0"})))]
        self.assertEqual(KittyWorkspaces(FakeTransport(tree)).sidebar_window_ids(), ())

    def test_closes_a_window_by_id(self) -> None:
        transport = FakeTransport()
        KittyWorkspaces(transport).close_window(SIDEBAR_ID)
        self.assertEqual(transport.closed, [SIDEBAR_ID])

    def test_releases_focus_through_the_workspace_kitten(self) -> None:
        transport = FakeTransport()
        KittyWorkspaces(transport).release_sidebar_focus()
        (action,) = transport.actions
        self.assertEqual(shlex.split(action), ["kitten", str(SCRIPTS / "workspace_kitten.py"), SIDEBAR_RELEASE])
        self.assertTrue(Path(KITTEN_PATH).is_file())


if __name__ == "__main__":
    unittest.main()
