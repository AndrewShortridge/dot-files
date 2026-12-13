"""The protocol contract with kitty-picker: fixtures this side writes and the Rust side reads, and the reverse.

crates/picker/tests/contract.rs is the other half; neither starts a process in the other language.
"""

from __future__ import annotations

import dataclasses
import json
import unittest
from pathlib import Path
from typing import Final

from kitty_float import spawn
from pickers import protocol
from pickers.protocol import Delete, Failed, Field, ProtocolError, Row, RowFile, Run, Trace, encode, parse_reply

FIXTURES: Final = Path(__file__).resolve().parents[3] / "crates" / "picker" / "tests" / "fixtures"
SAMPLE: Final = RowFile(
    "Command palette",
    (
        Row(
            "close window",
            (Field("⌥x ⌃⇧w ␣ c"), Field("Windows", search=True)),
            (Field("Close the active window"), Field("close_window", search=True)),
            frecency=5,
        ),
        Row('日本語 ✓ "quoted"'),
    ),
    "Run a command…",
)
"""The row file crates/picker/tests/contract.rs expects in rows-v4.json."""
TRACED: Final = dataclasses.replace(
    SAMPLE, trace=Trace(1_234_567_890_123, 1_234_569_012_345, "/run/user/1000/kitty-picker.trace")
)
"""The same with the trace on, as contract.rs expects it in rows-traced-v4.json."""
DELETING: Final = dataclasses.replace(SAMPLE, deletes=True)
"""The same from a Picker source that deletes rows, as contract.rs expects it in rows-deleting-v4.json."""


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class RowFileTest(unittest.TestCase):
    def test_the_encoder_writes_the_fixture_the_rust_side_parses(self) -> None:
        self.assertEqual(encode(SAMPLE), fixture("rows-v4.json"))

    def test_with_the_trace_on_the_encoder_adds_the_stamps_the_rust_side_parses(self) -> None:
        self.assertEqual(encode(TRACED), fixture("rows-traced-v4.json"))

    def test_a_source_that_deletes_says_so_as_the_rust_side_parses(self) -> None:
        self.assertEqual(encode(DELETING), fixture("rows-deleting-v4.json"))


class ReplyTest(unittest.TestCase):
    def test_the_rust_run_reply_parses(self) -> None:
        self.assertEqual(parse_reply(fixture("reply-run-v4.json")), Run(3))

    def test_the_rust_delete_reply_parses(self) -> None:
        self.assertEqual(parse_reply(fixture("reply-delete-v4.json")), Delete(3))

    def test_the_rust_error_reply_parses(self) -> None:
        self.assertEqual(
            parse_reply(fixture("reply-error-v4.json")),
            Failed("protocol version mismatch: row file v3, kitty-picker v4"),
        )

    def test_a_reply_of_another_version_names_both_versions(self) -> None:
        with self.assertRaisesRegex(ProtocolError, r"^protocol version mismatch: kitty-picker v3, launcher v4$"):
            parse_reply('{"version":3,"run":3}')

    def test_anything_else_is_malformed(self) -> None:
        for text in (
            "",
            "[]",
            '{"version":4}',
            '{"version":4,"run":-1}',
            '{"version":4,"run":true}',
            '{"version":4,"delete":-1}',
            '{"version":4,"delete":true}',
            '{"version":4,"delete":"1"}',
            "{",
        ):
            with self.subTest(text=text), self.assertRaisesRegex(ProtocolError, "^malformed reply"):
                parse_reply(text)


class ConstantsTest(unittest.TestCase):
    def test_the_shared_constants_are_the_rust_sides(self) -> None:
        constants: object = json.loads(fixture("constants-v4.json"))
        expected = {
            "reply_var": protocol.REPLY_VAR,
            "ready_env": spawn.READY_ENV,
            "chrome_lines": protocol.CHROME_LINES,
            "border_slot": protocol.BORDER_SLOT,
            "accent_slot": protocol.ACCENT_SLOT,
            "muted_slot": protocol.MUTED_SLOT,
            "match_slot": protocol.MATCH_SLOT,
            "selected_slot": protocol.SELECTED_SLOT,
        }
        self.assertEqual(constants, expected)


if __name__ == "__main__":
    unittest.main()
