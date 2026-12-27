"""The Command palette's Picker source: the Command table over fake kitty palette data and Chord spec leaves."""

from __future__ import annotations

import sys
import unittest
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Final
from unittest import mock

from float_fakes import ActionRunningBoss, FakeBordersModule, FakeTab, FakeWindow
from kitty_float.host import KittyInternalsMissing
from kitty_remote.live_testing import real_conf_line
from pickers.commands import (
    CHORD_SPEC,
    Binding,
    ChordLeaf,
    Command,
    Commands,
    KittyKeys,
    build,
    chord_leaves,
    command_table,
    load_chord_spec,
    load_kitty_keys,
    normaliser,
    palette,
    parse_keys_data,
    plain_help,
    render_keys,
)
from pickers.launcher import SOURCES
from pickers.next_waiting_agent import NEXT_WAITING_AGENT
from pickers.protocol import Field, Row
from which_key_live import LIVE_CONFIG

KITTY_MOD: Final = 5
"""ctrl+shift, as kitty holds it (shift=1, alt=2, ctrl=4, super=8)."""
SAVE_SESSION: Final = f"launch --type=overlay --cwd=current {LIVE_CONFIG}/scripts/ksession-save-prompt.sh"
PICKER_KITTEN: Final = f"kitten {LIVE_CONFIG}/scripts/picker_kitten.py"
"""How a Chord spec leaf opens a Picker: this, then the Picker source's name."""
SCROLLBACK: Final = f"kitten {Path.home()}/.local/share/nvim/lazy/kitty-scrollback.nvim/python/kitty_scrollback_nvim.py"
LAUNCH_HELP: Final = "Launch the specified program in a new window/tab/etc."
WORKSPACE_PICKER: Final = f"kitten  {LIVE_CONFIG}/scripts/picker_kitten.py workspaces"
"""The Chord spec's `g o`, written with two spaces where kitty's map has one: they merge by normalised string."""

BINDINGS: Final = (
    Binding("Action aliases", "kitty_mod+f1", "kitty_scrollback_nvim", "Run the specified kitten. See :doc:`/kittens/custom` for details"),
    Binding("Copy/paste", "", "copy_and_clear_or_interrupt", "Copy the selected text or send :kbd:`ctrl+c` to the program"),
    Binding("Window management", "alt+x", "close_window", "Close the currently active window"),
    Binding("Window management", "kitty_mod+w", "close_window", "Close the currently active window"),
    Binding("Window management", "", "neighboring_window", "Focus the neighboring window in the current tab"),
    Binding("Tab management", "kitty_mod+t", "new_tab_with_cwd", "Create a new tab with the working directory of the active window"),
    Binding("Miscellaneous", "", "launch", LAUNCH_HELP),
)  # fmt: skip
"""Entries of kitty's palette data, kitty's groups in kitty's order."""
LEAVES: Final = (
    ChordLeaf(("c",), "close_window", "close window", "Windows"),
    ChordLeaf(("t",), "new_tab_with_cwd", "new tab", "Tabs"),
    ChordLeaf(("shift+s",), SAVE_SESSION, "save session", "Sessions"),
    ChordLeaf(("slash",), SCROLLBACK, "scrollback in nvim", "Tools"),
    ChordLeaf(("g", "o"), WORKSPACE_PICKER, "go to workspace", "Workspaces"),
)
ALIASES: Final = {"kitty_scrollback_nvim": SCROLLBACK}


def resolve(definition: str) -> tuple[object, ...]:
    """A fake of kitty's alias_map.resolve_aliases: aliases expanded, whitespace collapsed, combine refused."""
    if definition.startswith("combine"):
        raise ValueError("combine is not resolved")
    words = ALIASES.get(definition, definition).split()
    return (tuple(words),) if words else ()


def kitty_keys(bindings: tuple[Binding, ...] = BINDINGS) -> KittyKeys:
    return KittyKeys(bindings, KITTY_MOD, normaliser(resolve))


def command(title: str, commands: list[Command]) -> Command:
    (found,) = [command for command in commands if command.title == title]
    return found


class BuildTest(unittest.TestCase):
    def setUp(self) -> None:
        self.commands = build(kitty_keys(), LEAVES)

    def test_a_chord_spec_leaf_launching_a_script_is_titled_by_its_description(self) -> None:
        self.assertEqual(
            command("save session", self.commands),
            Command("save session", "Sessions", ("␣ S",), LAUNCH_HELP, SAVE_SESSION),
        )

    def test_a_command_bound_directly_and_by_the_leader_chord_is_one_row_with_both_keys(self) -> None:
        self.assertEqual(
            command("new tab", self.commands),
            Command(
                "new tab", "Tabs", ("⌃⇧t", "␣ t"), "Create a new tab with the working directory of the active window",
                "new_tab_with_cwd",
            ),
        )  # fmt: skip
        self.assertEqual(command("close window", self.commands).keys, ("⌥x", "⌃⇧w", "␣ c"))
        self.assertEqual([c.action for c in self.commands].count("new_tab_with_cwd"), 1)

    def test_an_alias_merges_with_the_leaf_running_its_expansion(self) -> None:
        scrollback = command("scrollback in nvim", self.commands)
        self.assertEqual((scrollback.category, scrollback.keys), ("Tools", ("⌃⇧f1", "␣ /")))
        self.assertEqual(scrollback.help, "Run the specified kitten. See /kittens/custom for details")
        self.assertNotIn("kitty scrollback nvim", [c.title for c in self.commands])

    def test_an_unmapped_action_is_readable_with_no_keys_its_kitty_group_and_plain_help(self) -> None:
        self.assertEqual(
            command("copy and clear or interrupt", self.commands),
            Command(
                "copy and clear or interrupt", "Copy/paste", (), "Copy the selected text or send ctrl+c to the program",
                "copy_and_clear_or_interrupt",
            ),
        )  # fmt: skip

    def test_actions_merge_by_normalised_string(self) -> None:
        go_to = command("go to workspace", self.commands)
        self.assertEqual(go_to.action, WORKSPACE_PICKER)
        bindings = (Binding("Miscellaneous", "f5", f"{PICKER_KITTEN} workspaces", ""),)
        merged = build(kitty_keys(bindings), LEAVES)
        self.assertEqual(command("go to workspace", merged).keys, ("f5", "␣ g o"))

    def test_rows_group_by_chord_spec_sections_in_order_then_kittys_groups(self) -> None:
        categories = list(dict.fromkeys(command.category for command in self.commands))
        self.assertEqual(
            categories,
            ["Windows", "Tabs", "Sessions", "Tools", "Workspaces", "Copy/paste", "Window management", "Miscellaneous"],
        )

    def test_an_action_with_arguments_keeps_them_in_its_title(self) -> None:
        bindings = (Binding("Window management", "alt+h", "neighboring_window left", ""),)
        self.assertEqual([c.title for c in build(kitty_keys(bindings), ())], ["neighboring window left"])


class RowsTest(unittest.TestCase):
    def test_rows_show_keys_and_a_searched_category_and_a_footer_of_help_and_the_searched_action(self) -> None:
        commands = Commands(
            [
                Command("new tab", "Tabs", ("⌃⇧t", "␣ t"), "Create a new tab", "new_tab_with_cwd"),
                Command("debug config", "Debugging", (), "Show the configuration", "debug_config"),
            ],
            {"new_tab_with_cwd": 2},
        )
        self.assertEqual(
            commands.rows(),
            (
                Row(
                    "new tab",
                    (Field("⌃⇧t ␣ t"), Field("Tabs", search=True)),
                    (Field("Create a new tab"), Field("new_tab_with_cwd", search=True)),
                    frecency=2,
                ),
                Row(
                    "debug config",
                    (Field("—"), Field("Debugging", search=True)),
                    (Field("Show the configuration"), Field("debug_config", search=True)),
                ),
            ),
        )

    def test_running_a_row_runs_its_raw_action_against_the_target_window(self) -> None:
        commands = Commands(build(kitty_keys(), LEAVES), {})
        target = FakeWindow(1, FakeTab(FakeBordersModule()))
        boss = ActionRunningBoss({1: target})
        commands.run(boss, target, [c.title for c in build(kitty_keys(), LEAVES)].index("save session"))
        self.assertEqual(boss.ran, [(SAVE_SESSION, target)])

    def test_a_run_is_recorded_under_the_raw_action(self) -> None:
        commands = Commands(build(kitty_keys(), LEAVES), {})
        row = [c.title for c in build(kitty_keys(), LEAVES)].index("go to workspace")
        self.assertEqual(commands.usage_key(row), WORKSPACE_PICKER)


class FrecencyOrderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.grouped = [Command(f"c{n}", f"group {n // 4}", (), "", f"action_{n}") for n in range(12)]

    def titles(self, ranks: dict[str, int]) -> list[str]:
        return [row.title for row in Commands(self.grouped, ranks).rows()]

    def test_never_run_the_rows_stay_grouped(self) -> None:
        self.assertEqual(self.titles({}), [f"c{n}" for n in range(12)])

    def test_the_8_most_frecent_come_first_then_the_rest_grouped(self) -> None:
        ranks = {f"action_{n}": rank for rank, n in enumerate((11, 0, 5, 3, 9, 2, 7, 10, 4), start=1)}
        self.assertEqual(
            self.titles(ranks),
            ["c4", "c10", "c7", "c2", "c9", "c3", "c5", "c0"] + ["c1", "c6", "c8", "c11"],
            "c11, the least frecent of 9, keeps its grouped place",
        )


def mapped_action(key: str) -> str:
    """What kitty.conf maps `key` to."""
    return real_conf_line(f"map {key}").removeprefix(f"map {key} ")


PALETTE_KITTEN: Final = mapped_action("ctrl+shift+;")
"""What kitty.conf maps ctrl+shift+; to: the Chord spec's `␣ ?` must name the same kitten to share its row."""
WINDOW_PICKER_KITTEN: Final = mapped_action("ctrl+shift+i")
"""What kitty.conf maps ctrl+shift+i to: the Chord spec's `␣ f` must name the same kitten to share its row."""


class LeaderPaletteTest(unittest.TestCase):
    def test_the_leader_question_mark_and_ctrl_shift_semicolon_are_one_palette_row(self) -> None:
        bindings = (
            Binding("Miscellaneous", "ctrl+shift+;", PALETTE_KITTEN, LAUNCH_HELP),
            Binding("Miscellaneous", "", "command_palette", "Show the command palette"),
        )
        commands = build(kitty_keys(bindings), load_chord_spec(CHORD_SPEC))
        (palette,) = [c for c in commands if c.action == PALETTE_KITTEN]
        self.assertEqual((palette.title, palette.category, palette.keys), ("command palette", "Tools", ("⌃⇧;", "␣ ?")))
        (builtin,) = [c for c in commands if c.action == "command_palette"]
        self.assertEqual(builtin.keys, (), "kitty's built-in palette is listed, bound to nothing")

    def test_the_leader_f_and_ctrl_shift_i_are_one_window_picker_row(self) -> None:
        bindings = (Binding("Miscellaneous", "ctrl+shift+i", WINDOW_PICKER_KITTEN, LAUNCH_HELP),)
        commands = build(kitty_keys(bindings), load_chord_spec(CHORD_SPEC))
        (window_picker,) = [c for c in commands if c.action == WINDOW_PICKER_KITTEN]
        self.assertEqual(
            (window_picker.title, window_picker.category, window_picker.keys),
            ("go to window", "Sessions", ("⌃⇧i", "␣ f")),
        )


class GlyphTest(unittest.TestCase):
    def test_modifiers_are_glyphs_in_ctrl_shift_alt_super_order(self) -> None:
        cases = {
            "kitty_mod+t": "⌃⇧t",
            "ctrl+shift+tab": "⌃⇧tab",
            "shift+alt+w": "⇧⌥w",
            "alt+ctrl+x": "⌃⌥x",
            "super+x": "⌘x",
            "alt+\\": "⌥\\",
            "kitty_mod++": "⌃⇧+",
            "kitty_mod+p > f": "⌃⇧p f",
            "f5": "f5",
            "hyper+x": "hyper+x",
        }
        for keys, expected in cases.items():
            with self.subTest(keys=keys):
                self.assertEqual(render_keys(keys, KITTY_MOD), expected)

    def test_kitty_mod_follows_the_configured_modifiers(self) -> None:
        self.assertEqual(render_keys("kitty_mod+t", 2 | 8), "⌥⌘t")

    def test_identical_glyphs_show_once_and_no_keys_show_a_dash(self) -> None:
        bindings = (
            Binding("Window management", "kitty_mod+w", "close_window", ""),
            Binding("Window management", "ctrl+shift+w", "close_window", ""),
        )
        (closing,) = build(kitty_keys(bindings), ())
        self.assertEqual(closing.keys, ("⌃⇧w",))
        (row,) = Commands([Command("x", "y", (), "", "x")], {}).rows()
        self.assertEqual(row.cells[0].text, "—")


class PlainHelpTest(unittest.TestCase):
    def test_rst_markup_is_removed_from_kittys_help(self) -> None:
        cases = {
            "Run the specified kitten. See :doc:`/kittens/custom` for details": (
                "Run the specified kitten. See /kittens/custom for details"
            ),
            "Copy the selected text or send :kbd:`ctrl+c` to the program": (
                "Copy the selected text or send ctrl+c to the program"
            ),
            "See :opt:`visual_window_select_characters` for details.": (
                "See visual_window_select_characters for details."
            ),
            "Switch to the specified session. See :ref:`goto_session`.": "Switch to the specified session. See goto_session.",
            "See :doc:`custom shaders <custom-shaders>`": "See custom shaders",
            "See :opt:`share_connections <kitten-ssh.share_connections>` for details.": (
                "See share_connections for details."
            ),
            "Use ``smooth`` or `plain`\n  scrolling": "Use smooth or plain scrolling",
        }
        for rst, expected in cases.items():
            with self.subTest(rst=rst):
                self.assertEqual(plain_help(rst), expected)


class ChordSpecTest(unittest.TestCase):
    def test_the_chord_spec_loads_by_path_with_prefixes_walked(self) -> None:
        leaves = load_chord_spec(CHORD_SPEC)
        paths = {leaf.path: leaf for leaf in leaves}
        self.assertEqual(paths[("s",)].desc, "session picker")
        self.assertEqual(paths[("s",)].section, "Sessions")

    def test_go_to_finds_one_command_per_picker_each_opening_it_by_its_leader_chord(self) -> None:
        commands = build(kitty_keys(()), load_chord_spec(CHORD_SPEC))
        self.assertEqual(
            [(c.title, c.category, c.keys, c.action) for c in commands if c.title.startswith("go to")],
            [
                ("go to window", "Sessions", ("␣ f",), f"{PICKER_KITTEN} windows"),
                ("go to tab", "Sessions", ("␣ F",), f"{PICKER_KITTEN} tabs"),
                ("go to agent", "Sessions", ("␣ A",), f"{PICKER_KITTEN} agents"),
                ("go to workspace", "Workspaces", ("␣ g o",), f"{PICKER_KITTEN} workspaces"),
            ],
        )
        for name in ("windows", "tabs", "agents", "workspaces"):
            self.assertIn(name, SOURCES)

    def test_next_waiting_agent_is_one_command_run_by_its_leader_chord(self) -> None:
        commands = build(kitty_keys(()), load_chord_spec(CHORD_SPEC))
        self.assertEqual(
            [(c.title, c.category, c.keys, c.action) for c in commands if c.title == "next waiting agent"],
            [("next waiting agent", "Sessions", ("␣ a",), f"{PICKER_KITTEN} {NEXT_WAITING_AGENT}")],
        )

    def test_malformed_entries_are_read_as_the_which_key_chord_trie_reads_them(self) -> None:
        spec: list[object] = [
            {"key": "a", "action": "x", "desc": "ok", "section": "S"},
            {"key": 1, "action": "x", "desc": "bad key"},
            {"key": "", "action": "x", "desc": "empty key"},
            {"key": "e", "action": "", "desc": "empty action"},
            "not an entry",
            {"key": "g", "group": "+g", "children": [{"key": "b", "action": "y", "desc": "deep"}, {"key": "c"}]},
            {"key": "n", "action": "z"},
        ]
        self.assertEqual(
            chord_leaves(spec),
            [
                ChordLeaf(("a",), "x", "ok", "S"),
                ChordLeaf(("g", "b"), "y", "deep", ""),
                ChordLeaf(("n",), "z", "n", ""),
            ],
        )

    def test_a_missing_chord_spec_raises(self) -> None:
        with self.assertRaises(OSError):
            load_chord_spec(Path("/nonexistent/which_key_spec.py"))


class NormaliserTest(unittest.TestCase):
    def test_what_kitty_refuses_is_only_whitespace_normalised(self) -> None:
        def refuse(definition: str) -> tuple[object, ...]:
            raise KeyError(definition)

        self.assertEqual(normaliser(refuse)("combine  :  a :b"), "combine : a :b")
        self.assertEqual(normaliser(resolve)("kitty_scrollback_nvim"), normaliser(resolve)(SCROLLBACK))


DATA: Final = {
    "modes": {
        "": {
            "Copy/paste": [{"key": "", "action": "a", "definition": "a", "help": "A", "long_help": ""}],
            "Action aliases": [{"key": "f1", "action": "kitten", "definition": "x", "help": "X", "alias": "x"}],
            "Extra": [{"key": "f2", "action": "e", "definition": "e", "help": "E"}],
        },
    },
    "category_order": {"": ["Action aliases", "Copy/paste"]},
}


class KittyKeysTest(unittest.TestCase):
    def test_kittys_palette_data_in_kittys_category_order(self) -> None:
        self.assertEqual(
            parse_keys_data(DATA),
            (
                Binding("Action aliases", "f1", "x", "X"),
                Binding("Copy/paste", "", "a", "A"),
                Binding("Extra", "f2", "e", "E"),
            ),
        )

    def test_palette_data_of_another_shape_is_named(self) -> None:
        cases: dict[str, object] = {
            "['modes']": {"category_order": {"": []}},
            "['modes']['']": {"modes": {}, "category_order": {"": []}},
            "['category_order']['']": {"modes": {"": {}}, "category_order": {}},
            "entry key/definition/help": {"modes": {"": {"C": [{"key": 1}]}}, "category_order": {"": ["C"]}},
        }
        for name, data in cases.items():
            with self.subTest(name=name), self.assertRaises(KittyInternalsMissing) as raised:
                parse_keys_data(data)
            self.assertIn(name, str(raised.exception))

    def test_reads_kittys_options_and_palette_data(self) -> None:
        options = _options()
        with _palette_module(collect_keys_data=_collect):
            keys = load_kitty_keys(options)
        self.assertEqual((keys.bindings, keys.kitty_mod), (parse_keys_data(DATA), KITTY_MOD))
        self.assertEqual(keys.normalise("kitty_scrollback_nvim"), keys.normalise(SCROLLBACK))

    def test_a_missing_internal_is_named(self) -> None:
        good = _options()
        cases: dict[str, tuple[dict[str, Callable[[object], object]], object]] = {
            "kittens.command_palette.main.collect_keys_data": ({}, good),
            "options.kitty_mod": ({"collect_keys_data": _collect}, SimpleNamespace(alias_map=good.alias_map)),
            "options.alias_map.resolve_aliases": (
                {"collect_keys_data": _collect},
                SimpleNamespace(kitty_mod=KITTY_MOD),
            ),
        }
        for name, (attributes, options) in cases.items():
            with (
                self.subTest(name=name),
                _palette_module(**attributes),
                self.assertRaises(KittyInternalsMissing) as raised,
            ):
                load_kitty_keys(options)
            self.assertIn(name, str(raised.exception))
            self.assertIn("the Pickers", str(raised.exception))

    def test_outside_kitty_the_palette_data_builder_is_missing(self) -> None:
        with (
            mock.patch.dict(sys.modules, {"kittens.command_palette.main": None}),
            self.assertRaises(KittyInternalsMissing) as raised,
        ):
            load_kitty_keys(SimpleNamespace())
        self.assertIn("`kittens.command_palette.main`", str(raised.exception))


class CommandTableTest(unittest.TestCase):
    """The Command table is reused only while kitty's options object and the Chord spec's leaves are the ones it was
    built from: a config load (a new options object) or a Chord spec edit (new leaves) shows on the next open."""

    def setUp(self) -> None:
        self.collected: list[object] = []
        self.data: object = DATA
        self.enterContext(_palette_module(collect_keys_data=self._collect))

    def _collect(self, options: object) -> object:
        self.collected.append(options)
        return self.data

    def test_the_same_kitty_and_chord_spec_reuse_the_table(self) -> None:
        options = _options()
        first = command_table(options, LEAVES)
        self.assertIs(command_table(options, LEAVES), first)
        self.assertEqual(self.collected, [options], "kitty's palette data read once")

    def test_a_config_load_shows_its_keys_on_the_next_open(self) -> None:
        command_table(_options(), LEAVES)
        self.data = {
            "modes": {"": {"Extra": [{"key": "f9", "action": "new_window", "definition": "new_window", "help": "N"}]}},
            "category_order": {"": ["Extra"]},
        }
        table = command_table(_options(), LEAVES)
        self.assertEqual(command("new window", list(table)).keys, ("f9",))

    def test_a_chord_spec_edit_shows_on_the_next_open(self) -> None:
        options = _options()
        command_table(options, LEAVES)
        edited = (ChordLeaf(("z",), "new_window", "fresh window", "Windows"),)
        self.assertIn("fresh window", [c.title for c in command_table(options, edited)])

    def test_an_open_with_the_same_ranks_reuses_the_rows_and_a_new_run_reorders_them(self) -> None:
        with mock.patch("pickers.commands.kitty_options", return_value=_options()):
            first = palette({})
            again = palette({})
            ranked = palette({"close_window": 9})
        self.assertIs(again.rows(), first.rows())
        self.assertEqual((ranked.usage_key(0), ranked.rows()[0].frecency), ("close_window", 9))


def _options() -> SimpleNamespace:
    """A new kitty options object, as kitty makes on every config load."""
    return SimpleNamespace(kitty_mod=KITTY_MOD, alias_map=SimpleNamespace(resolve_aliases=resolve))


def _collect(_opts: object) -> object:
    return DATA


@contextmanager
def _palette_module(**attributes: Callable[[object], object]) -> Generator[None]:
    """kittens.command_palette.main with `attributes`, while the block runs."""
    module = ModuleType("kittens.command_palette.main")
    vars(module).update(attributes)
    with mock.patch.dict(sys.modules, {"kittens.command_palette.main": module}):
        yield


if __name__ == "__main__":
    unittest.main()
