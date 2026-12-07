#!/usr/bin/env python3
# Fixture-table unit tests for the pure navigation + layout core (issue 03).
# Covers the STICKY nav reducer (nav_step: Descend/Dispatch/Pop/CANCEL/STAY,
# root-aware Backspace, stack purity) and the minimal single-column
# layout_block (groups-after-plain partition, declared-order preservation,
# aligned key column), plus the char_to_key / display_key maps.
#
# Asserts only via the public interface of which_key_nav + chord_trie. Stdlib
# unittest, no terminal / socket / real-time wait, so it runs under both
# miniconda python3 and kitty's bundled python.
import os
import sys
import unittest

# repo root on sys.path so `from kittens.* import ...` works, and scripts/ for
# chord_keys (which which_key_nav imports).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(1, os.path.join(os.path.dirname(__file__), "..", ".."))

from chord_keys import char_to_key, display_key  # noqa: E402
from kittens import which_key_spec  # noqa: E402
from kittens.chord_trie import build, navigate, entries, sections, Prefix  # noqa: E402
from kittens.which_key_nav import (  # noqa: E402
    nav_step,
    layout_block,
    filter_tab_entries,
    filter_workspace_entries,
    filter_numbered_sections,
    Descend,
    Dispatch,
    Pop,
    CANCEL,
    STAY,
    KEY_ESC,
    KEY_BACKSPACE,
)

# A small fixture spec: leaves + one nested group with second-level leaves,
# in a deliberately non-alphabetical order to prove order is preserved.
FIXTURE_SPEC = [
    {"key": "c", "action": "close_window", "desc": "close window"},
    {"key": "bar", "action": "launch --location=vsplit --cwd=current", "desc": "split vertical"},
    {"key": "minus", "action": "launch --location=hsplit --cwd=current", "desc": "split horizontal"},
    {
        "key": "w",
        "group": "window",
        "children": [
            {"key": "h", "action": "neighboring_window left", "desc": "focus left"},
            {"key": "j", "action": "neighboring_window down", "desc": "focus down"},
            {"key": "k", "action": "neighboring_window up", "desc": "focus up"},
        ],
    },
]


def _root_stack():
    return [build(FIXTURE_SPEC)]


def _group_stack():
    # [root, w] — descended one level into the "window" group.
    root = build(FIXTURE_SPEC)
    result = navigate(root, "w")
    assert isinstance(result, Prefix)
    return [root, result.node]


class NavStep(unittest.TestCase):
    def test_root_leaf_dispatches(self):
        # Leaf key at root -> Dispatch with the action string (close popup).
        cases = [
            ("c", "close_window"),
            ("bar", "launch --location=vsplit --cwd=current"),
            ("minus", "launch --location=hsplit --cwd=current"),
        ]
        for key, action in cases:
            with self.subTest(key=key):
                result = nav_step(_root_stack(), key)
                self.assertIsInstance(result, Dispatch)
                self.assertEqual(result.action, action)

    def test_root_group_descends(self):
        # Group key at root -> Descend; the node exposes the sub-entries.
        result = nav_step(_root_stack(), "w")
        self.assertIsInstance(result, Descend)
        self.assertEqual([k for k, _, _ in entries(result.node)], ["h", "j", "k"])

    def test_root_unbound_stays(self):
        self.assertIs(nav_step(_root_stack(), "z"), STAY)

    def test_root_esc_cancels(self):
        self.assertIs(nav_step(_root_stack(), KEY_ESC), CANCEL)

    def test_root_backspace_cancels(self):
        self.assertIs(nav_step(_root_stack(), KEY_BACKSPACE), CANCEL)

    def test_group_backspace_pops_to_root(self):
        stack = _group_stack()
        result = nav_step(stack, KEY_BACKSPACE)
        self.assertIsInstance(result, Pop)
        self.assertIs(result.node, stack[0])  # parent is the root node

    def test_group_leaf_dispatches(self):
        result = nav_step(_group_stack(), "h")
        self.assertIsInstance(result, Dispatch)
        self.assertEqual(result.action, "neighboring_window left")

    def test_group_unbound_stays(self):
        self.assertIs(nav_step(_group_stack(), "z"), STAY)

    def test_group_esc_cancels(self):
        self.assertIs(nav_step(_group_stack(), KEY_ESC), CANCEL)

    def test_does_not_mutate_stack(self):
        # Purity: nav_step never mutates the passed stack, whatever the result.
        for stack_factory, key in [
            (_root_stack, "c"),  # Dispatch
            (_root_stack, "w"),  # Descend
            (_root_stack, "z"),  # STAY
            (_root_stack, KEY_ESC),  # CANCEL
            (_group_stack, KEY_BACKSPACE),  # Pop
        ]:
            with self.subTest(key=key):
                stack = stack_factory()
                before_len = len(stack)
                before_ids = [id(n) for n in stack]
                nav_step(stack, key)
                self.assertEqual(len(stack), before_len)
                self.assertEqual([id(n) for n in stack], before_ids)


class LayoutBlock(unittest.TestCase):
    def test_groups_sorted_after_plain_order_preserved(self):
        # entries() returns declared order (c, bar, minus, w); layout_block
        # keeps the three plain rows first in declared order, then the group.
        root = build(FIXTURE_SPEC)
        lines = layout_block(entries(root))
        keycells = [line.split("  ")[0].strip() for line in lines]
        self.assertEqual(keycells, ["c", "|", "-", "+w"])

    def test_groups_after_plain_with_interleaved_input(self):
        # A group declared BEFORE some plain rows must still land after them.
        interleaved = [
            ("w", "window", True),
            ("c", "close window", False),
            ("bar", "split vertical", False),
        ]
        lines = layout_block(interleaved)
        keycells = [line.split("  ")[0].strip() for line in lines]
        self.assertEqual(keycells, ["c", "|", "+w"])

    def test_key_column_aligned(self):
        # The separator must appear at the same index on every line (the key
        # column is left-padded to a common width).
        root = build(FIXTURE_SPEC)
        lines = layout_block(entries(root))
        sep_positions = {line.index("->") for line in lines}
        self.assertEqual(len(sep_positions), 1)

    def test_group_label_prefixed_and_named(self):
        root = build(FIXTURE_SPEC)
        lines = layout_block(entries(root))
        group_line = [ln for ln in lines if ln.strip().startswith("+w")][0]
        self.assertTrue(group_line.strip().startswith("+w"))
        self.assertTrue(group_line.rstrip().endswith("window"))

    def test_leaf_shows_description(self):
        root = build(FIXTURE_SPEC)
        lines = layout_block(entries(root))
        c_line = [ln for ln in lines if ln.startswith("c")][0]
        self.assertTrue(c_line.rstrip().endswith("close window"))

    def test_empty_entries(self):
        self.assertEqual(layout_block([]), [])


class DisplayKey(unittest.TestCase):
    def test_display_key_map(self):
        cases = [
            ("bar", "|"),
            ("minus", "-"),
            ("slash", "/"),
            ("shift+slash", "?"),
            ("c", "c"),
            ("shift+h", "H"),
            ("shift+s", "S"),
            ("shift+f3", "shift+f3"),  # no single glyph: verbatim
        ]
        for key_name, expected in cases:
            with self.subTest(key_name=key_name):
                self.assertEqual(display_key(key_name), expected)


class CharToKey(unittest.TestCase):
    def test_char_to_key_map(self):
        cases = [
            ("|", "bar"),
            ("-", "minus"),
            ("/", "slash"),
            ("a", "a"),
            ("", ""),
            # Shifted glyphs (the on_text / no-keyboard-protocol path): a shifted
            # key arrives as its glyph, which must still name the shift+ chord.
            ("?", "shift+slash"),
            ("H", "shift+h"),
            ("S", "shift+s"),
            ("Z", "shift+z"),
        ]
        for ch, expected in cases:
            with self.subTest(ch=ch):
                self.assertEqual(char_to_key(ch), expected)


class FilterTabEntries(unittest.TestCase):
    # Rows as chord_trie.entries() emits them: (key, desc, is_group). Digits
    # 1..9 are goto_tab N; 0 is goto_tab -1 (last-visited tab).
    ROWS = [
        ("t", "new tab", False),
        ("1", "tab 1", False),
        ("2", "tab 2", False),
        ("3", "tab 3", False),
        ("9", "tab 9", False),
        ("0", "last tab", False),
        ("slash", "scrollback", False),
        ("g", "+group", True),
    ]

    def _keys(self, tab_count):
        return [r[0] for r in filter_tab_entries(self.ROWS, tab_count)]

    def test_count_bounds_digits_and_zero_needs_two_tabs(self):
        cases = [
            # one tab: no numbered chord beyond 1, and nothing to toggle to
            (1, ["t", "1", "slash", "g"]),
            (2, ["t", "1", "2", "0", "slash", "g"]),
            (3, ["t", "1", "2", "3", "0", "slash", "g"]),
            # count above the bound spec keeps every row
            (12, ["t", "1", "2", "3", "9", "0", "slash", "g"]),
            # degenerate count hides every tab row, keeps the rest in order
            (0, ["t", "slash", "g"]),
        ]
        for tab_count, expected in cases:
            with self.subTest(tab_count=tab_count):
                self.assertEqual(self._keys(tab_count), expected)

    def test_unknown_count_keeps_everything(self):
        # None = the live query failed; never hide chords that still dispatch.
        self.assertEqual(filter_tab_entries(self.ROWS, None), self.ROWS)

    def test_rows_pass_through_verbatim(self):
        # Surviving rows are the same tuples (desc/is_group untouched).
        out = filter_tab_entries(self.ROWS, 2)
        self.assertEqual(out[1], ("1", "tab 1", False))
        self.assertEqual(out[-1], ("g", "+group", True))


class FilterWorkspaceEntries(unittest.TestCase):
    ROWS = [
        ("o", "go to workspace", False),
        ("0", "last workspace", False),
        ("1", "workspace 1", False),
        ("2", "workspace 2", False),
        ("9", "workspace 9", False),
        ("b", "toggle sidebar", False),
    ]

    def test_count_bounds_digits_and_zero_always_stays(self):
        cases = [
            # no Workspace open: nothing to jump to, `0` still flips back
            (0, ["o", "0", "b"]),
            (1, ["o", "0", "1", "b"]),
            (2, ["o", "0", "1", "2", "b"]),
            (12, ["o", "0", "1", "2", "9", "b"]),
        ]
        for count, expected in cases:
            with self.subTest(workspace_count=count):
                got = filter_workspace_entries(self.ROWS, count)
                self.assertEqual([r[0] for r in got], expected)

    def test_unknown_count_keeps_everything(self):
        self.assertEqual(filter_workspace_entries(self.ROWS, None), self.ROWS)


class FilterNumberedSections(unittest.TestCase):
    # The real spec: digits at the root are goto_tab, under `g` they are
    # Workspaces, so each count must only ever trim its own section.
    def setUp(self):
        root = build(which_key_spec.SPEC)
        self.root_secs = sections(root)
        self.g_secs = sections(navigate(root, "g").node)

    @staticmethod
    def _keys(secs):
        return {label: [r[0] for r in rows] for label, rows in secs}

    def test_tab_count_trims_only_root_go_to_tab(self):
        root = self._keys(filter_numbered_sections(self.root_secs, 2, 0))
        self.assertEqual(root["Go to tab"], ["1", "2", "0"])
        # The workspace count never reaches root rows.
        self.assertEqual(root["Tabs"], self._keys(self.root_secs)["Tabs"])
        self.assertEqual(root["Workspaces"], ["g"])

    def test_one_tab_never_hides_g_0(self):
        # One reachable tab drops the root `0`, but `g 0` (last Workspace)
        # lives in another section and stays.
        root = self._keys(filter_numbered_sections(self.root_secs, 1, 3))
        self.assertEqual(root["Go to tab"], ["1"])
        g = self._keys(filter_numbered_sections(self.g_secs, 1, 3))
        self.assertEqual(g["Workspaces"], ["o", "c", "s", "0", "x", "n", "p"])
        self.assertEqual(g["Go to Workspace"], ["1", "2", "3"])
        self.assertEqual(g["Sidebar"], ["b", "f"])

    def test_workspace_count_trims_g_digits_regardless_of_tabs(self):
        g = self._keys(filter_numbered_sections(self.g_secs, 9, 2))
        self.assertEqual(g["Go to Workspace"], ["1", "2"])
        g = self._keys(filter_numbered_sections(self.g_secs, 0, 0))
        self.assertEqual(g["Go to Workspace"], [])

    def test_unknown_counts_keep_everything(self):
        self.assertEqual(filter_numbered_sections(self.root_secs, None, None), self.root_secs)
        self.assertEqual(filter_numbered_sections(self.g_secs, None, None), self.g_secs)


if __name__ == "__main__":
    unittest.main()
