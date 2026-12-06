"""Line prompt on a real pseudo-terminal: what a typed line, Esc and Ctrl+D hand back, and the tty left as found."""

from __future__ import annotations

import os
import pty
import termios
import unittest
from collections.abc import Generator
from contextlib import contextmanager

from kitty_workspaces.line_prompt import LinePrompt, open_prompt


@contextmanager
def typed_into(keys: bytes) -> Generator[tuple[LinePrompt, int]]:
    """A prompt on a fresh pty whose user has typed `keys`; the pty's master end, to read what the prompt showed."""
    master, tty = pty.openpty()
    try:
        with open_prompt(os.ttyname(tty)) as prompt:
            os.write(master, keys)
            yield prompt, master
    finally:
        os.close(tty)
        os.close(master)


class LinePromptTest(unittest.TestCase):
    def test_a_line_ended_by_enter_is_the_answer_edited_by_the_line_discipline(self) -> None:
        with typed_into(b"prox\x7fj\n") as (prompt, master):
            self.assertEqual(prompt.ask("Name: "), "proj")
            self.assertIn(b"Name: ", os.read(master, 1024))

    def test_esc_or_end_of_file_cancels_at_once(self) -> None:
        for keys in (b"proj\x1b", b"\x1b", b"\x04", b"\x1b[A"):
            with self.subTest(keys=keys), typed_into(keys) as (prompt, _):
                self.assertIsNone(prompt.ask("Name: "))

    def test_an_empty_line_is_an_empty_answer(self) -> None:
        with typed_into(b"\n") as (prompt, _):
            self.assertEqual(prompt.ask("Name: "), "")

    def test_messages_show_on_their_own_line(self) -> None:
        with typed_into(b"") as (prompt, master):
            prompt.tell("bad name")
            self.assertEqual(os.read(master, 1024), b"bad name\r\n")

    def test_the_tty_mode_is_restored_after(self) -> None:
        master, tty = pty.openpty()
        try:
            before = termios.tcgetattr(tty)
            with open_prompt(os.ttyname(tty)):
                self.assertNotEqual(termios.tcgetattr(tty), before)
            self.assertEqual(termios.tcgetattr(tty), before)
        finally:
            os.close(tty)
            os.close(master)


if __name__ == "__main__":
    unittest.main()
