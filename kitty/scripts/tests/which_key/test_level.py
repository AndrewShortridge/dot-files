"""The level message, the launcher's half of its contract with the Which-key popup's binary: the fixtures this side
writes and crates/which_key/tests/contract.rs parses, and the level builder over a Chord spec's trie."""

from __future__ import annotations

import json
import runpy
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Final, cast
from unittest import mock

from chord_keys import display_key
from kitty_float import protocol, spawn
from leader_chord import level
from leader_chord.chord_code import ChordSpecFile
from leader_chord.chords import ChordNode
from leader_chord.level import (
    Level,
    NumberedCounts,
    OtherVersion,
    Refused,
    Row,
    Section,
    TraceReport,
    Unreadable,
    UnreadableTrace,
    encode,
    read_report,
)
from leader_chord_fakes import (
    CHORD_SPEC,
    KEY_ACTION,
    MODE_NAME,
    REPO,
    SHORTCUT_ACTION,
    TARGET_ID,
    RecordingCounts,
    chord_spec_file,
    level_fixture,
    unknown_counts,
)
from leader_chord_kitten import LEADER_KEY
from pickers.json_object import JsonObject, parse_json

# The repo root on sys.path, so the Chord spec's numbered sections import as test_nav imports them.
sys.path.insert(0, str(REPO))
from kittens.which_key_spec import GOTO_TAB, GOTO_WORKSPACE

SAMPLE: Final = Level(
    "which-key",
    (
        Section("Windows", (Row("|", "split vertical", False), Row("?", '日本語 ✓ "quoted"', False))),
        Section("Workspaces", (Row("g", "+workspaces", True), Row("w", "pick workspace", False))),
        Section(None, (Row("H", "left", False),)),
    ),
)
"""The level in level-v1.json: three sections, the last headerless; display keys; a group row declared before a plain
row of its section; and text JSON escapes or leaves as is."""


class LevelMessageTest(unittest.TestCase):
    def test_the_encoder_writes_the_fixture_the_binary_parses(self) -> None:
        self.assertEqual(encode(SAMPLE).decode(), level_fixture("level-v1.json"))

    def test_the_shared_constants_are_the_binarys(self) -> None:
        constants: object = json.loads(level_fixture("constants-v1.json"))
        expected = {
            "version": level.VERSION,
            "pipe_env": spawn.PIPE_ENV,
            "box_var": protocol.BOX_VAR,
            "area_env": protocol.AREA_ENV,
            "report_var": level.REPORT_VAR,
        }
        self.assertEqual(constants, expected)


class LevelBuilderTest(unittest.TestCase):
    """The chords' level builder over a Chord spec loaded as the launcher loads it."""

    def setUp(self) -> None:
        spec = [
            {"key": "bar", "action": "launch --location=vsplit", "desc": "split vertical", "section": "Windows"},
            {"key": "x", "action": "close_tab", "section": "Tabs"},
            {"key": "shift+slash", "action": "kitten help.py", "desc": "help", "section": "Windows"},
            {"key": "shift+h", "action": "neighboring_window left", "desc": "left"},
            {"key": "g", "group": "+workspaces", "children": [{"key": "o", "action": "goto", "desc": "open"}]},
        ]
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.chords = chord_spec_file(scratch, spec).load()

    def test_the_root_level_is_its_sections_in_declared_order_with_keys_as_they_show(self) -> None:
        root = self.chords.level(TARGET_ID, (), self.chords.trie)

        self.assertEqual(
            root,
            Level(
                "which-key",
                (
                    Section("Windows", (Row("|", "split vertical", False), Row("?", "help", False))),
                    Section("Tabs", (Row("x", "x", False),)),
                    Section(None, (Row("H", "left", False), Row("g", "+workspaces", True))),
                ),
            ),
        )

    def test_a_level_below_the_root_is_titled_with_the_keys_pressed(self) -> None:
        workspaces = self.chords.trie.children["g"]

        below = self.chords.level(TARGET_ID, ("g",), workspaces)

        self.assertEqual(below, Level("which-key g", (Section(None, (Row("o", "open", False),)),)))


NUMBERED_SPEC: Final = [
    *({"key": str(n), "action": f"goto_tab {n}", "desc": f"tab {n}", "section": GOTO_TAB} for n in range(1, 10)),
    {"key": "0", "action": "goto_tab -1", "desc": "last tab", "section": GOTO_TAB},
    {"key": "x", "action": "close_tab", "desc": "close tab", "section": "Tabs"},
    {
        "key": "g",
        "group": "+workspaces",
        "children": [
            *(
                {"key": str(n), "action": f"select {n}", "desc": f"workspace {n}", "section": GOTO_WORKSPACE}
                for n in range(1, 10)
            ),
            {"key": "0", "action": "last", "desc": "last workspace", "section": "Workspaces"},
        ],
    },
]
"""The Chord spec's numbered rows as it declares them: `1`..`9` and `0` going to tabs at the root, `g 1`..`g 9` going
to Workspaces, each beside a row of another section."""


def keys_by_section(shown: Level) -> dict[str | None, list[str]]:
    return {section.header: [row.key for row in section.rows] for section in shown.sections}


class NumberedRowsLevelTest(unittest.TestCase):
    """The level builder leaving out the numbered rows beyond the live counts its count source reads."""

    def setUp(self) -> None:
        scratch = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.counts = RecordingCounts()
        self.chords = chord_spec_file(scratch, NUMBERED_SPEC, self.counts).load()

    def level_with(self, counts: NumberedCounts, *keys: str) -> Level:
        """The level reached by `keys`, built while the count source reads `counts`."""
        self.counts.counts = counts
        node = self.chords.trie
        for key in keys:
            node = node.children[key]
        return self.chords.level(TARGET_ID, keys, node)

    def test_the_root_level_lists_go_to_tab_rows_only_for_the_tabs_the_tab_bar_shows(self) -> None:
        three = keys_by_section(self.level_with(NumberedCounts(3, 2)))
        one = keys_by_section(self.level_with(NumberedCounts(1, 2)))

        self.assertEqual(three, {GOTO_TAB: ["1", "2", "3", "0"], "Tabs": ["x"], None: ["g"]})
        self.assertEqual(one[GOTO_TAB], ["1"], "with one tab there is no last tab to go to")

    def test_a_level_lists_go_to_workspace_rows_only_for_the_open_workspaces(self) -> None:
        below = keys_by_section(self.level_with(NumberedCounts(3, 2), "g"))

        self.assertEqual(below, {GOTO_WORKSPACE: ["1", "2"], "Workspaces": ["0"]})

    def test_a_count_unknown_shows_every_numbered_row_of_its_section(self) -> None:
        root = keys_by_section(self.level_with(NumberedCounts(None, 2)))
        below = keys_by_section(self.level_with(NumberedCounts(3, None), "g"))

        self.assertEqual(root[GOTO_TAB], [*map(str, range(1, 10)), "0"])
        self.assertEqual(below[GOTO_WORKSPACE], [str(n) for n in range(1, 10)])

    def test_the_counts_are_read_once_for_each_level_built_and_not_by_loading_the_chords(self) -> None:
        self.assertEqual(self.counts.reads, [], "loading the chords read the counts")

        _ = self.level_with(NumberedCounts(3, 2))
        _ = self.level_with(NumberedCounts(3, 2), "g")

        self.assertEqual(self.counts.reads, [TARGET_ID, TARGET_ID], "once per level, for the Target window")


def spec_entries(value: object) -> list[JsonObject]:
    """A Chord spec level's entries, `value` read back from JSON (parse_json)."""
    assert isinstance(value, list), value
    entries = [entry for entry in cast("list[object]", value) if isinstance(entry, JsonObject)]
    assert len(entries) == len(cast("list[object]", value)), value
    return entries


def declared_sections(entries: Sequence[JsonObject]) -> dict[str, str | None]:
    """Each key of a Chord spec level, in declared order, with the section it is declared in (None for none): a key
    declared again keeps its first place and takes its last section, as the chord trie keeps it."""
    sections: dict[str, str | None] = {}
    for entry in entries:
        section, key = entry.get("section"), entry["key"]
        assert isinstance(key, str), entry
        sections[key] = section if isinstance(section, str) and section else None
    return sections


class RealChordSpecLevelTest(unittest.TestCase):
    """The levels the launcher builds over the real Chord spec, held to the spec as written."""

    def test_every_level_lists_every_valid_next_key_once_under_its_declared_section_in_order(self) -> None:
        # Count unknown: every numbered row shows, so the spec's rows are held to as written.
        chords = ChordSpecFile(
            CHORD_SPEC, MODE_NAME, KEY_ACTION.format, SHORTCUT_ACTION.format, LEADER_KEY, unknown_counts
        ).load()
        spec = parse_json(json.dumps(runpy.run_path(str(CHORD_SPEC))["SPEC"]))
        pending: list[tuple[tuple[str, ...], ChordNode, list[JsonObject]]] = [((), chords.trie, spec_entries(spec))]
        while pending:  # one prefix per pass; the trie is finite, so the levels run out
            keys, node, entries = pending.pop()
            declared = declared_sections(entries)
            with self.subTest(level=keys):
                self.assertEqual(list(node.order), list(declared), "the trie holds the spec's keys")
                built = chords.level(TARGET_ID, keys, node)
                shown = [(row.key, section.header) for section in built.sections for row in section.rows]
                headers = list(dict.fromkeys(declared.values()))
                expected = [
                    (display_key(key), header)
                    for header in headers
                    for key, section in declared.items()
                    if section == header
                ]
                self.assertEqual(shown, expected)
                self.assertEqual(len({key for key, _ in shown}), len(shown), "each key once")
                self.assertEqual([section.header for section in built.sections], headers)
            for key in node.order:
                child = node.children[key]
                if child.order:
                    (children,) = [entry["children"] for entry in entries if entry["key"] == key][-1:]
                    pending.append(((*keys, key), child, spec_entries(children)))


class ReportTest(unittest.TestCase):
    """The binary's reports, as the launcher reads them: refusal-v1.json is what the Rust crate reports for a level of
    version 0, trace-report-v1.json what it reports traced."""

    def test_each_fixture_reads_as_its_kind(self) -> None:
        refusal = level_fixture("refusal-v1.json")
        self.assertEqual(read_report(refusal), Refused("level message version mismatch: level v0, kitty-which-key v1"))
        self.assertEqual(read_report(level_fixture("trace-report-v1.json")), TraceReport(1800, 20900, 22700))
        with mock.patch.object(level, "VERSION", 0):  # the launcher that sent level-v0.json
            other_version = read_report(refusal)
        self.assertEqual(other_version, OtherVersion(level=0, binary=1))
        assert isinstance(other_version, OtherVersion)
        error: object = json.loads(refusal)["error"]
        self.assertEqual(other_version.why(), error, "named in the binary's words")

    def test_another_version_is_named_whatever_else_the_report_holds(self) -> None:
        other = level.VERSION + 1
        for report in (
            f'{{"version":{other}}}',
            f'{{"version":{other},"error":7}}',
            f'{{"run":3,"version":{other}}}',
            f'{{"version":{other},"trace":{{"started_us":1,"ready_us":2,"first_frame_us":3}}}}',
        ):
            with self.subTest(report=report):
                self.assertEqual(read_report(report), OtherVersion(level.VERSION, other))

    def test_a_report_the_launcher_cannot_read_is_unreadable_or_an_unreadable_trace(self) -> None:
        this = level.VERSION
        stamps = '"started_us":1,"ready_us":2,"first_frame_us":3'
        for report, kind in (
            ("", Unreadable),
            ("not json", Unreadable),
            ("[]", Unreadable),
            (f'"{this}"', Unreadable),
            ('{"error":"x"}', Unreadable),
            (f'{{"version":"{this}","error":"x"}}', Unreadable),
            ('{"version":true,"error":"x"}', Unreadable),
            (f'{{"version":{this}}}', Unreadable),
            (f'{{"version":true,"trace":{{{stamps}}}}}', Unreadable),
            (f'{{"version":{this},"trace":{{"started_us":1,"ready_us":2}}}}', UnreadableTrace),
            (f'{{"version":{this},"trace":{{"started_us":-1,"ready_us":2,"first_frame_us":3}}}}', UnreadableTrace),
            (f'{{"version":{this},"trace":{{"started_us":true,"ready_us":2,"first_frame_us":3}}}}', UnreadableTrace),
            (f'{{"version":{this},"trace":{{"started_us":1.5,"ready_us":2,"first_frame_us":3}}}}', UnreadableTrace),
        ):
            with self.subTest(report=report):
                self.assertEqual(read_report(report), kind(report))


NESTED_SPEC: Final = [
    {
        "key": "g",
        "group": "+go",
        "children": [
            {
                "key": "bar",
                "group": "+split",
                "children": [
                    {"key": "shift+slash", "action": "kitten help.py", "desc": "help"},
                    {"key": "w", "action": "kitten pick.py", "desc": "pick workspace"},
                ],
            }
        ],
    },
    {"key": "shift+u", "group": "+upper", "children": [{"key": "x", "action": "close_tab", "desc": "close tab"}]},
]
"""A level two prefixes below the root, the second prefix's key showing otherwise (`bar` as `|`), and a prefix whose
key shows otherwise at the root (`shift+u` as `U`)."""


def prefix_paths(trie: ChordNode) -> list[tuple[tuple[str, ...], ChordNode]]:
    """Every level of `trie` with the keys that lead to it from the root, the root first."""
    paths: list[tuple[tuple[str, ...], ChordNode]] = []
    pending: list[tuple[tuple[str, ...], ChordNode]] = [((), trie)]
    while pending:  # one prefix per pass; the trie is finite, so the levels run out
        keys, node = pending.pop()
        paths.append((keys, node))
        pending.extend(((*keys, key), child) for key, child in node.children.items() if child.order)
    return paths


class NestedLevelTest(unittest.TestCase):
    """A level below the root as the popup shows it on a level change: titled `which-key`, then the keys pressed so
    far as they show."""

    def setUp(self) -> None:
        self.chords = chord_spec_file(Path(self.enterContext(tempfile.TemporaryDirectory())), NESTED_SPEC).load()

    def test_the_encoder_writes_the_nested_fixture_the_binary_parses(self) -> None:
        keys = ("g", "bar")
        node = self.chords.trie.children["g"].children["bar"]

        self.assertEqual(
            encode(self.chords.level(TARGET_ID, keys, node)).decode(), level_fixture("level-v1-nested.json")
        )

    def test_every_level_is_titled_which_key_then_the_keys_pressed_so_far_as_they_show(self) -> None:
        real = ChordSpecFile(
            CHORD_SPEC, MODE_NAME, KEY_ACTION.format, SHORTCUT_ACTION.format, LEADER_KEY, unknown_counts
        )
        cases = (
            ("the real Chord spec", real.load(), {(): "which-key", ("g",): "which-key g"}),
            (
                "NESTED_SPEC",
                self.chords,
                {(): "which-key", ("g",): "which-key g", ("g", "bar"): "which-key g |", ("shift+u",): "which-key U"},
            ),
        )
        for name, chords, expected in cases:
            with self.subTest(spec=name):
                shown = {keys: chords.level(TARGET_ID, keys, node).title for keys, node in prefix_paths(chords.trie)}
                self.assertEqual(shown, expected)


if __name__ == "__main__":
    unittest.main()
