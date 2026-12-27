#!/usr/bin/env python3
# The chord trie's robustness: a Chord spec mixing good and malformed entries
# still builds, and EVERY good entry stays reachable (the end-to-end framing of
# issue 02's build-level skip: "the rest of the trie remains usable").
#
# Stdlib unittest only; no terminal, socket, or real-time wait — runs under both
# miniconda python3 and kitty's bundled python.
import os
import sys
import unittest

# repo root on sys.path so `from kittens.* import ...` works.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

from kittens.chord_trie import (  # noqa: E402
    build,
    navigate,
    entries,
    Prefix,
    Leaf,
    NO_MATCH,
)


# A spec that interleaves several GOOD entries with several MALFORMED ones of
# every shape build() recognizes, plus a nested group whose own children mix
# good + bad, and a prefix whose children are ALL bad (so the prefix itself is
# dropped). The good entries are deliberately positioned AFTER bad ones to prove
# a skip never aborts the rest of the build.
MALFORMED_SPEC = [
    "not-a-dict",  # bad: entry not a dict
    {"action": "orphan", "desc": "no key"},  # bad: missing 'key'
    {"key": "", "action": "empty_key"},  # bad: empty 'key'
    {"key": "c", "action": "close_window", "desc": "close window"},  # GOOD leaf
    {"key": "x"},  # bad: neither leaf nor prefix
    {"key": "e", "action": "", "desc": "empty"},  # bad: empty 'action'
    {"key": "bar", "action": "vsplit", "desc": "split"},  # GOOD leaf (after bad)
    {
        "key": "dead",
        "group": "dead",
        "children": [  # bad: all-bad children
            "not-a-dict",
            {"key": "q"},  # neither leaf nor prefix
        ],
    },
    {
        "key": "w",
        "group": "window",
        "children": [  # GOOD nested prefix
            {"key": "h", "action": "neighboring_window left", "desc": "left"},
            {"key": "z"},  # bad child, sibling survives
            {"key": "j", "action": "neighboring_window down", "desc": "down"},
        ],
    },
]


class MalformedSpecPartialTrie(unittest.TestCase):
    """AC 1 (end-to-end): a malformed/partial entry is skipped while the rest of
    the trie still builds and remains usable — asserted via navigate()/entries(),
    never by poking Node fields."""

    def test_build_does_not_raise(self):
        # The whole point: one (or many) bad entries must not abort the build.
        build(MALFORMED_SPEC)  # must not raise

    def test_good_entries_all_reachable(self):
        root = build(MALFORMED_SPEC)
        # Every GOOD top-level leaf still dispatches.
        for key, action in [("c", "close_window"), ("bar", "vsplit")]:
            with self.subTest(key=key):
                result = navigate(root, key)
                self.assertIsInstance(result, Leaf)
                self.assertEqual(result.action, action)

    def test_good_nested_prefix_after_malformed_still_navigates(self):
        # The 'w' group sits AFTER a malformed entry and an all-bad prefix; it
        # must still build and its surviving children still navigate.
        root = build(MALFORMED_SPEC)
        w = navigate(root, "w")
        self.assertIsInstance(w, Prefix)
        # The good children survive; the bad sibling ('z') is gone.
        self.assertEqual(
            [k for k, _, _ in entries(w.node)],
            ["h", "j"],
        )
        self.assertIsInstance(navigate(w.node, "h"), Leaf)
        self.assertIs(navigate(w.node, "z"), NO_MATCH)

    def test_bad_keys_are_no_match(self):
        root = build(MALFORMED_SPEC)
        # The malformed entries left NO bindings behind.
        for key in ["x", "e", "dead", ""]:
            with self.subTest(key=key):
                self.assertIs(navigate(root, key), NO_MATCH)

    def test_all_bad_prefix_dropped_not_present(self):
        root = build(MALFORMED_SPEC)
        # The 'dead' prefix had only malformed children -> the prefix itself is
        # skipped, so it appears nowhere in the usable trie.
        keys = [k for k, _, _ in entries(root)]
        self.assertNotIn("dead", keys)
        # Only the three GOOD top-level entries survive, in declared order.
        self.assertEqual(keys, ["c", "bar", "w"])

    def test_skips_are_recorded_as_warnings(self):
        # build records every skip so the launcher can report them; here we
        # just confirm the partial-build left a non-empty audit trail.
        root = build(MALFORMED_SPEC)
        self.assertTrue(root.warnings)


if __name__ == "__main__":
    unittest.main()
