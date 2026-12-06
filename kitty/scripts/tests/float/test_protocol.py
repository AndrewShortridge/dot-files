"""The size protocol: what a floating window's program writes, and which values the host accepts."""

from __future__ import annotations

import base64
import re
import unittest

from kitty_float.protocol import BOX_VAR, BoxSize, parse, request, value

_SET_USER_VAR = re.compile(r"\x1b\]1337;SetUserVar=([^=]+)=([A-Za-z0-9+/=]*)\x07")


class RequestTest(unittest.TestCase):
    def test_kitty_decodes_the_request_to_a_value_parse_reads_back(self) -> None:
        for size in (BoxSize(1, 1), BoxSize(42, 7), BoxSize(300, 120)):
            with self.subTest(size=size):
                match = _SET_USER_VAR.fullmatch(request(size))
                assert match is not None, f"not one OSC 1337 SetUserVar: {request(size)!r}"
                self.assertEqual(match[1], BOX_VAR)
                self.assertEqual(parse(base64.b64decode(match[2]).decode()), size)

    def test_value_is_columns_x_lines(self) -> None:
        self.assertEqual(value(BoxSize(42, 7)), "42x7")


class ParseTest(unittest.TestCase):
    def test_rejects_what_is_not_a_size_of_at_least_one_cell(self) -> None:
        for text in ("", "x", "42", "42x", "x7", "0x7", "42x0", "-1x7", "4.5x7", "ax7", "42x7x1", " 42x7", "42 x 7"):
            with self.subTest(text=text):
                self.assertIsNone(parse(text))
