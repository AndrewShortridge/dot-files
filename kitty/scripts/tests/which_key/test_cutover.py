#!/usr/bin/env python3
# Fixture-table unit tests for the issue-08 cutover. Two concerns:
#
#   1. resolve_key — the one new pure helper the cutover adds (which_key_nav).
#      It resolves a live key-event to a spec key name: first via an injected
#      matches_fn (the driver passes key_event.matches; here a fake), then via
#      the char_to_key glyph fallback. This is what lets the migrated spec's
#      shifted/named keys (shift+h, slash, shift+slash, ...) resolve, while
#      bar/minus keep going through the glyph map.
#
#   2. Spec integrity / conf parity — the migrated which_key_spec.SPEC must
#      build cleanly (no warnings) and every native ctrl+space>... chord from
#      the OLD kitty.conf must remain reachable and dispatch the EXACT same
#      action string. The 27-row CONF_CHORDS table below is the regression
#      guard for "matching today's behavior exactly" at the data level — it
#      catches a typo'd action or a dropped chord without needing a terminal.
#
# Asserts only via the public interface (resolve_key / char_to_key, build /
# navigate, Leaf). Stdlib unittest, no terminal / socket / real-time wait, so
# it runs under both miniconda python3 and kitty's bundled python.
import os
import sys
import unittest

# repo root on sys.path so `from kittens.* import ...` works, and scripts/ for
# the Workspace kitten's command names (kitty_workspaces.kitten_command) and
# the key name <-> glyph table (chord_keys).
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from kittens.chord_trie import build, navigate, sections, Leaf, Prefix  # noqa: E402
from chord_keys import char_to_key, display_key  # noqa: E402
from kittens.which_key_nav import resolve_key  # noqa: E402
from kittens import which_key_spec as spec_mod  # noqa: E402
from kitty_workspaces.kitten_command import (  # noqa: E402
    CLOSE,
    LAST,
    MOVE_TAB_BACKWARD,
    MOVE_TAB_FORWARD,
    NEXT,
    PREVIOUS,
    SAVE_RECIPE,
    SELECT,
    SIDEBAR_FOCUS,
    SIDEBAR_TOGGLE,
    kitten_action,
)


# A matches_fn fake: matches() is True only for the key names in `truthy`.
def _fake_matches(truthy):
    truthy = set(truthy)
    return lambda candidate: candidate in truthy


class ResolveKey(unittest.TestCase):
    def test_shifted_key_resolves_via_matches(self):
        # candidates declare shift+h; the event matches shift+h; text "H" is
        # irrelevant because matches wins first.
        got = resolve_key(["shift+h"], _fake_matches(["shift+h"]), "H")
        self.assertEqual(got, "shift+h")

    def test_named_keys_resolve_via_matches(self):
        cases = [
            (["slash"], "slash", "/"),
            (["shift+slash"], "shift+slash", "?"),
        ]
        for candidates, name, text in cases:
            with self.subTest(name=name):
                got = resolve_key(candidates, _fake_matches([name]), text)
                self.assertEqual(got, name)

    def test_glyph_fallback_when_no_candidate_matches(self):
        # No candidate matches -> char_to_key(text): | -> bar, - -> minus.
        all_false = _fake_matches([])
        self.assertEqual(resolve_key(["bar", "minus"], all_false, "|"), "bar")
        self.assertEqual(resolve_key(["bar", "minus"], all_false, "-"), "minus")

    def test_plain_letter_fallback(self):
        # A plain letter not surfaced by matches still resolves via the glyph
        # fallback (char_to_key returns it verbatim).
        got = resolve_key(["c"], _fake_matches([]), "c")
        self.assertEqual(got, "c")

    def test_no_resolution_returns_empty(self):
        # No match and no usable text -> "" (driver treats as STAY/no-op).
        self.assertEqual(resolve_key(["c"], _fake_matches([]), ""), "")
        self.assertEqual(resolve_key([], _fake_matches([]), ""), "")

    def test_first_declared_candidate_wins(self):
        # When matches_fn would be True for several candidates, the FIRST in
        # declared order is returned (drives `for candidate in candidates`).
        got = resolve_key(["shift+h", "h"], _fake_matches(["shift+h", "h"]), "H")
        self.assertEqual(got, "shift+h")

    def test_matches_precedes_glyph_fallback(self):
        # If a candidate matches, the glyph fallback is NOT consulted even when
        # text would map to a different key.
        got = resolve_key(["bar"], _fake_matches(["bar"]), "-")
        self.assertEqual(got, "bar")

    def test_bad_candidate_name_is_skipped(self):
        # A matches_fn that raises on one candidate must not abort resolution.
        def matches(candidate):
            if candidate == "boom":
                raise ValueError("bad key name")
            return candidate == "c"

        got = resolve_key(["boom", "c"], matches, "c")
        self.assertEqual(got, "c")


# The 26 native ctrl+space>... chords from the OLD kitty.conf, plus
# ctrl+space>l (focus right), which the old conf never defined and was added
# after cutover so the leader nav set matches bare ctrl+hjkl, as
# (key_path, expected_action). key_path is the sequence of spec key names to
# walk from the root (flat migration -> every path is a single key). The
# scrollback action is the EXPANDED kitten form (NOT the kitty_scrollback_nvim
# alias), as it was when kitty @ action ran the chords and did not expand it.
_SCROLLBACK = "kitten /home/andrew/.local/share/nvim/lazy/kitty-scrollback.nvim/python/kitty_scrollback_nvim.py"

CONF_CHORDS = [
    (["bar"], "launch --location=vsplit --cwd=current"),
    (["minus"], "launch --location=hsplit --cwd=current"),
    (["c"], "close_window"),
    (["h"], "neighboring_window left"),
    (["j"], "neighboring_window down"),
    (["k"], "neighboring_window up"),
    (["l"], "neighboring_window right"),
    (["shift+h"], "move_window left"),
    (["shift+j"], "move_window down"),
    (["shift+k"], "move_window up"),
    (["shift+l"], "move_window right"),
    (["m"], "toggle_layout stack"),
    (["w"], "focus_visible_window"),  # added post-cutover (pane picker)
    (["r"], "start_resizing_window"),
    (["t"], "new_tab_with_cwd"),
    (["x"], "close_tab"),
    (["n"], "next_tab"),
    (["p"], "previous_tab"),
    (["shift+n"], " ".join(kitten_action(MOVE_TAB_FORWARD))),  # Workspace order kept (workspace-snapshots 09)
    (["shift+p"], " ".join(kitten_action(MOVE_TAB_BACKWARD))),
    (["shift+r"], "set_tab_title"),
    (["1"], "goto_tab 1"),  # added post-cutover (numbered tabs)
    (["2"], "goto_tab 2"),
    (["3"], "goto_tab 3"),
    (["4"], "goto_tab 4"),
    (["5"], "goto_tab 5"),
    (["6"], "goto_tab 6"),
    (["7"], "goto_tab 7"),
    (["8"], "goto_tab 8"),
    (["9"], "goto_tab 9"),
    (["0"], "goto_tab -1"),
    (["slash"], _SCROLLBACK),
    # added post-cutover (copy mode)
    (
        ["left_bracket"],
        "launch --type=overlay --stdin-source=@screen_scrollback "
        "--stdin-add-formatting --stdin-add-line-wrap-markers "
        "/home/andrew/.config/kitty/scripts/copy-mode.sh",
    ),
    # the Command palette Picker (issue 03 of the Command palette), not kitty's built-in one
    (["shift+slash"], "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py commands"),
    # added post-cutover (Drawer, workspaces-drawer issue 01)
    (["d"], "launch --type=background --cwd=current /home/andrew/.config/kitty/scripts/drawer.py toggle"),
    # the Session picker (issue 09 of the Command palette)
    (["s"], "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py sessions"),
    (["shift+s"], "launch --type=overlay --cwd=current /home/andrew/.config/kitty/scripts/ksession-save-prompt.sh"),
    (["f"], "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py windows"),
    # the Tab picker (issue 07 of the Command palette)
    (["shift+f"], "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py tabs"),
    (["v"], "launch --type=overlay --cwd=current /home/andrew/.config/kitty/scripts/scrollback-viewer.sh"),
    # the Session picker's load mode (issue 11 of the Command palette)
    (["o"], "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py load-session"),
]


# The `g` Workspaces group (workspaces-drawer issue 02's key table): the only
# prefix, every chord a NEW two-key path, so no migrated keystroke changes.
def _kitten(*subcommand):
    return " ".join(kitten_action(*subcommand))


WORKSPACE_CHORDS = [
    (["g", "o"], "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py workspaces"),
    (["g", "c"], "launch --type=overlay --cwd=current /home/andrew/.config/kitty/scripts/workspace_create.py"),
    (["g", "s"], _kitten(SAVE_RECIPE)),
    (["g", "0"], _kitten(LAST)),
    (["g", "x"], _kitten(CLOSE)),
    (["g", "n"], _kitten(NEXT)),
    (["g", "p"], _kitten(PREVIOUS)),
    *[(["g", str(n)], _kitten(SELECT, str(n))) for n in range(1, 10)],
    (["g", "b"], _kitten(SIDEBAR_TOGGLE)),
    (["g", "f"], _kitten(SIDEBAR_FOCUS)),
]


class SpecIntegrity(unittest.TestCase):
    def test_build_has_no_warnings(self):
        # A well-formed migrated spec builds with zero skipped entries.
        root = build(spec_mod.SPEC)
        self.assertEqual(root.warnings, [])

    def test_all_conf_chords_present(self):
        # Guard against silently dropping (or adding) a chord: the 27 migrated
        # chords plus `w` (pane picker), `1`-`9`/`0` (numbered tabs), `[`
        # (copy mode), `d` (Drawer) and `F` (Tab picker), all added after the
        # cutover, plus the one `g` prefix holding the 18 Workspace chords.
        self.assertEqual(len(CONF_CHORDS), 41)
        self.assertEqual(len(WORKSPACE_CHORDS), 18)
        self.assertEqual(len(spec_mod.SPEC), 42)
        g_node = navigate(build(spec_mod.SPEC), "g").node
        self.assertEqual(len(g_node.order), len(WORKSPACE_CHORDS))

    def test_every_conf_chord_dispatches_exact_action(self):
        # Walk the trie per key in each path; the terminal node must be a Leaf
        # whose action equals the OLD conf action string exactly (and, for the
        # `g` group, issue 02's key table).
        root = build(spec_mod.SPEC)
        for key_path, expected in CONF_CHORDS + WORKSPACE_CHORDS:
            with self.subTest(chord=">".join(key_path)):
                node = root
                result = None
                for key in key_path:
                    result = navigate(node, key)
                    if hasattr(result, "node"):
                        node = result.node
                self.assertIsInstance(
                    result,
                    Leaf,
                    "chord %r did not resolve to a leaf" % ">".join(key_path),
                )
                self.assertEqual(result.action, expected)

    def test_scrollback_stores_expanded_alias_not_the_alias_name(self):
        # Finding #2 as a test: the slash chord must NOT store the
        # kitty_scrollback_nvim action_alias (as kitty @ action needed once).
        root = build(spec_mod.SPEC)
        result = navigate(root, "slash")
        self.assertIsInstance(result, Leaf)
        self.assertTrue(result.action.startswith("kitten "))
        self.assertNotIn("kitty_scrollback_nvim ", result.action + " ")
        self.assertEqual(result.action, _SCROLLBACK)

    def test_migrated_chords_stay_top_level_and_g_is_the_only_prefix(self):
        # Every migrated chord keeps its exact keystroke: a single key that
        # resolves to a Leaf at the root (no synthetic w/t group). New chords
        # may only live in a NEW group, and `g` (Workspaces) is the only one.
        # Popup grouping of the flat chords is the display-only "section".
        root = build(spec_mod.SPEC)
        for key_path, _ in CONF_CHORDS:
            with self.subTest(chord=">".join(key_path)):
                self.assertEqual(len(key_path), 1)
                self.assertIsInstance(navigate(root, key_path[0]), Leaf)
        prefixes = [k for k in root.order if isinstance(navigate(root, k), Prefix)]
        self.assertEqual(prefixes, ["g"])

    def test_every_spec_key_is_reachable_by_typing_its_glyph(self):
        # A real keypress that produces text reaches the driver through
        # on_text -> char_to_key (kitty's Handler.on_key_event never calls
        # on_key for it), so the glyph the popup shows for a key must map back
        # to that key's spec name. A named key with no char_to_key entry
        # renders fine but can never be typed: `slash` was dead this way.
        def spec_keys(node):
            for key in node.order:
                yield key
                result = navigate(node, key)
                if not isinstance(result, Leaf):
                    yield from spec_keys(result.node)

        for key in spec_keys(build(spec_mod.SPEC)):
            with self.subTest(key=key):
                self.assertEqual(char_to_key(display_key(key)), key)

    def test_every_chord_has_a_popup_section(self):
        # Every row renders under a header: no unsectioned (None) run, and
        # the headers come out in the declared reading order.
        secs = sections(build(spec_mod.SPEC))
        self.assertEqual(
            [label for label, _ in secs],
            ["Windows", "Navigate", "Tabs", "Go to tab", "Sessions", "Tools", "Workspaces"],
        )
        # The migrated chords plus the one `g` group row.
        self.assertEqual(sum(len(rows) for _, rows in secs), len(CONF_CHORDS) + 1)
        self.assertEqual(dict(secs)["Workspaces"], [("g", "+workspaces", True)])
        # The numbered-tab rows live together so filter_numbered_sections trims
        # one section, never leaving a header over an empty block.
        goto = dict(secs)["Go to tab"]
        self.assertEqual([k for k, _, _ in goto], list("1234567890"))

    def test_workspace_group_sections(self):
        # Inside `g`: the Workspace chords, then `1`-`9` together under their
        # own header (trimmed to the open Workspaces), then the Sidebar.
        g_node = navigate(build(spec_mod.SPEC), "g").node
        secs = sections(g_node)
        self.assertEqual(
            [(label, [k for k, _, _ in rows]) for label, rows in secs],
            [
                ("Workspaces", ["o", "c", "s", "0", "x", "n", "p"]),
                ("Go to Workspace", list("123456789")),
                ("Sidebar", ["b", "f"]),
            ],
        )


if __name__ == "__main__":
    unittest.main()
