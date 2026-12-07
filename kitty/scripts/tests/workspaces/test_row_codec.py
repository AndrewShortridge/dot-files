"""Row codec: the rows kitty pushes to its Sidebar survive the trip, stay within a fixed size, and say when they cannot."""

from __future__ import annotations

import unittest

from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.row_codec import (
    MAX_MESSAGE_BYTES,
    MAX_NAME_BYTES,
    MAX_ROWS,
    VERSION,
    RowMessageError,
    decode_rows,
    encode_rows,
)


def rows(*names: str, active: str | None = None, tab_count: int = 1) -> tuple[WorkspaceRow, ...]:
    return tuple(
        WorkspaceRow(name=name, index=index, is_active=name == active, tab_count=tab_count)
        for index, name in enumerate(names, start=1)
    )


class RoundTripTest(unittest.TestCase):
    def test_rows_come_back_equal(self) -> None:
        cases = {
            "no Workspace": (),
            "one, active": rows("alpha", active="alpha"),
            "none active": rows("alpha", "beta proj", "gamma"),
            "names of any script": rows("ünïcødé", "日本語", "a b\tc", active="日本語"),
            "tab counts": tuple(WorkspaceRow(f"w{n}", n, n == 2, n * 300) for n in range(1, 4)),
        }
        for name, sent in cases.items():
            with self.subTest(name):
                self.assertEqual(decode_rows(encode_rows(sent)), sent)

    def test_the_largest_rows_that_fit_come_back_equal(self) -> None:
        names = [f"{n:02d}" + "é" * ((MAX_NAME_BYTES - 2) // 2) + "x" for n in range(MAX_ROWS)]
        sent = rows(*names, active=names[-1], tab_count=0xFFFF)
        self.assertEqual({len(name.encode()) for name in names}, {MAX_NAME_BYTES})
        self.assertEqual(decode_rows(encode_rows(sent)), sent)


class SizeTest(unittest.TestCase):
    def test_the_maximum_message_size_is_pinned(self) -> None:
        # A version and a count byte, then 64 rows of a flags byte, two tab-count bytes, a length byte and 255 name bytes.
        self.assertEqual(MAX_MESSAGE_BYTES, 2 + 64 * (1 + 2 + 1 + 255))
        self.assertEqual(MAX_MESSAGE_BYTES, 16578)

    def test_the_largest_message_is_exactly_the_maximum_size(self) -> None:
        sent = rows(*(f"{n:03d}" + "x" * (MAX_NAME_BYTES - 3) for n in range(MAX_ROWS)), tab_count=0xFFFF)
        self.assertEqual(len(encode_rows(sent)), MAX_MESSAGE_BYTES)


class RowCapTest(unittest.TestCase):
    def assertDidNotFit(self, sent: tuple[WorkspaceRow, ...]) -> None:
        message = encode_rows(sent)
        self.assertLessEqual(len(message), MAX_MESSAGE_BYTES)
        with self.assertRaisesRegex(RowMessageError, "did not fit"):
            decode_rows(message)

    def test_more_rows_than_the_cap_are_never_cut_short(self) -> None:
        self.assertDidNotFit(rows(*(f"w{n}" for n in range(MAX_ROWS + 1))))

    def test_a_name_longer_than_the_cap_is_never_cut_short(self) -> None:
        self.assertDidNotFit(rows("alpha", "é" * 128))

    def test_more_tabs_than_the_count_holds_are_never_cut_short(self) -> None:
        self.assertDidNotFit(rows("alpha", tab_count=0x10000))


class RefusedTest(unittest.TestCase):
    def test_an_unknown_version_is_refused(self) -> None:
        message = encode_rows(rows("alpha", active="alpha"))
        for version in (0, VERSION + 1, 0xFF):
            with self.subTest(version=version), self.assertRaisesRegex(RowMessageError, "version"):
                decode_rows(bytes([version]) + message[1:])

    def test_a_malformed_message_is_refused(self) -> None:
        good = encode_rows(rows("alpha", "beta"))
        cases = {
            "empty": b"",
            "no count": bytes([VERSION]),
            "more rows than the cap": bytes([VERSION, MAX_ROWS + 1]),
            "a row cut short": good[:4],
            "a name cut short": good[:-1],
            "bytes after the last row": good + b"\0",
            "a name not UTF-8": bytes([VERSION, 1, 0, 0, 1, 1, 0xFF]),
            "longer than any message": bytes([VERSION, 0]) + b"\0" * MAX_MESSAGE_BYTES,
        }
        for name, message in cases.items():
            with self.subTest(name), self.assertRaises(RowMessageError):
                decode_rows(message)


if __name__ == "__main__":
    unittest.main()
