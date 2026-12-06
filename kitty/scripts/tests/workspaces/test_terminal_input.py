"""Terminal input decoding: keys, arrows, SGR mouse, focus reports, and sequences split across reads."""

from __future__ import annotations

import unittest

from kitty_workspaces.terminal_input import (
    DOWN,
    ENTER,
    ESCAPE,
    LEFT_BUTTON,
    UP,
    Focus,
    InputDecoder,
    InputEvent,
    Key,
    Mouse,
)


def decoded(*reads: bytes) -> list[InputEvent]:
    decoder = InputDecoder()
    return [event for data in reads for event in decoder.feed(data)]


class KeyTest(unittest.TestCase):
    def test_printable_ascii_is_its_own_key(self) -> None:
        self.assertEqual(decoded(b"jkq1 9"), [Key("j"), Key("k"), Key("q"), Key("1"), Key(" "), Key("9")])

    def test_carriage_return_is_enter(self) -> None:
        self.assertEqual(decoded(b"\r"), [Key(ENTER)])

    def test_escape_and_enter_in_kitty_disambiguate_mode(self) -> None:
        self.assertEqual(decoded(b"\x1b[27u\x1b[13u"), [Key(ESCAPE), Key(ENTER)])

    def test_keypad_enter_is_enter(self) -> None:
        self.assertEqual(decoded(b"\x1b[57414u"), [Key(ENTER)])

    def test_caps_lock_and_num_lock_leave_keys_unmodified(self) -> None:
        # Esc and keypad Enter with Num Lock, Down with Caps Lock, Up with both
        self.assertEqual(
            decoded(b"\x1b[27;129u\x1b[57414;129u\x1b[1;65B\x1b[1;193A"),
            [Key(ESCAPE), Key(ENTER), Key(DOWN), Key(UP)],
        )

    def test_arrows(self) -> None:
        self.assertEqual(decoded(b"\x1b[A\x1b[B\x1b[1;1A"), [Key(UP), Key(DOWN), Key(UP)])

    def test_modified_keys_decode_to_nothing(self) -> None:
        # ctrl+up, shift+esc, alt+j (kitty disambiguate mode), ctrl+c, ctrl+up with Num Lock, super+esc
        self.assertEqual(decoded(b"\x1b[1;5A\x1b[27;2u\x1b[106;3u\x1b[99;5u\x1b[1;133A\x1b[27;9u"), [])

    def test_other_bytes_decode_to_nothing(self) -> None:
        self.assertEqual(decoded(b"\t\x7f\x03\n", "é".encode(), b"\x1b[C\x1b[15~"), [])


class MouseTest(unittest.TestCase):
    def test_left_press_and_release_at_zero_based_cells(self) -> None:
        self.assertEqual(
            decoded(b"\x1b[<0;4;6M\x1b[<0;4;6m"),
            [Mouse(LEFT_BUTTON, x=3, y=5, pressed=True), Mouse(LEFT_BUTTON, x=3, y=5, pressed=False)],
        )

    def test_modifiers_are_dropped_but_motion_is_kept(self) -> None:
        # ctrl+left press, then a left-button drag
        self.assertEqual(
            decoded(b"\x1b[<16;2;3M\x1b[<32;2;4M"),
            [Mouse(LEFT_BUTTON, x=1, y=2, pressed=True), Mouse(32, x=1, y=3, pressed=True)],
        )

    def test_right_and_middle_buttons(self) -> None:
        self.assertEqual(
            decoded(b"\x1b[<2;1;1M\x1b[<1;1;1M"),
            [Mouse(2, x=0, y=0, pressed=True), Mouse(1, x=0, y=0, pressed=True)],
        )

    def test_a_report_without_three_numbers_decodes_to_nothing(self) -> None:
        self.assertEqual(decoded(b"\x1b[<0;4M\x1b[<0;;1M\x1b[<0;1;2;3M"), [])


class FocusTest(unittest.TestCase):
    def test_focus_in_and_out(self) -> None:
        self.assertEqual(decoded(b"\x1b[I\x1b[O"), [Focus(focused=True), Focus(focused=False)])


class StreamTest(unittest.TestCase):
    def test_events_keep_their_order_within_one_read(self) -> None:
        self.assertEqual(
            decoded(b"\x1b[Ij\x1b[<0;1;2M\r\x1b[27u"),
            [Focus(focused=True), Key("j"), Mouse(LEFT_BUTTON, x=0, y=1, pressed=True), Key(ENTER), Key(ESCAPE)],
        )

    def test_a_sequence_split_at_every_byte_decodes_once_complete(self) -> None:
        data = b"\x1b[<0;12;3M\x1b[27u\x1b[A"
        decoder = InputDecoder()
        events = [decoder.feed(data[position : position + 1]) for position in range(len(data))]
        self.assertEqual(events[-1], [Key(UP)])
        self.assertEqual(
            [event for batch in events for event in batch],
            [Mouse(LEFT_BUTTON, x=11, y=2, pressed=True), Key(ESCAPE), Key(UP)],
        )
        self.assertEqual(events[0], [])

    def test_a_lone_escape_waits_for_the_next_read(self) -> None:
        decoder = InputDecoder()
        self.assertEqual(decoder.feed(b"j\x1b"), [Key("j")])
        self.assertEqual(decoder.feed(b"[27u"), [Key(ESCAPE)])

    def test_an_escape_not_starting_a_csi_is_dropped_alone(self) -> None:
        self.assertEqual(decoded(b"\x1bjk"), [Key("j"), Key("k")])
        self.assertEqual(decoded(b"\x1b\x1b[A"), [Key(UP)])

    def test_a_malformed_csi_is_dropped_up_to_the_byte_breaking_it(self) -> None:
        self.assertEqual(decoded(b"\x1b[12\rk"), [Key(ENTER), Key("k")])


if __name__ == "__main__":
    unittest.main()
