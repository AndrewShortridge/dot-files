"""Nudge channel: the watcher's row messages reach this kitty's Sidebar only, never block, and the latest one wins."""

from __future__ import annotations

import os
import select
import socket
import unittest

from kitty_workspaces.fakes import unused_kitty_pid
from kitty_workspaces.nudge import RowReceiver, nudge_address, send_rows
from kitty_workspaces.row_codec import MAX_MESSAGE_BYTES, RowMessageError, decode_rows

UID = os.getuid()


class SendRowsTest(unittest.TestCase):
    def test_with_no_sidebar_listening_is_silent(self) -> None:
        send_rows(UID, unused_kitty_pid(), b"\x01\x00")

    def test_reaches_only_the_sidebar_of_its_kitty(self) -> None:
        kitty_pid = unused_kitty_pid()
        receiver = RowReceiver(UID, kitty_pid)
        other = RowReceiver(UID, kitty_pid + 1)
        self.addCleanup(receiver.close)
        self.addCleanup(other.close)

        send_rows(UID, kitty_pid, b"rows")

        readable, _, _ = select.select([receiver, other], [], [], 1.0)
        self.assertEqual(readable, [receiver])
        self.assertEqual(receiver.drain(), b"rows")

    def test_never_blocks_when_the_sidebar_falls_behind(self) -> None:
        kitty_pid = unused_kitty_pid()
        receiver = RowReceiver(UID, kitty_pid)
        self.addCleanup(receiver.close)

        # Far more than a unix datagram queue holds (net.unix.max_dgram_qlen, 512 by default).
        for n in range(5000):
            send_rows(UID, kitty_pid, n.to_bytes(2))

        self.assertIsNotNone(receiver.drain())


class RowReceiverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty_pid = unused_kitty_pid()
        self.receiver = RowReceiver(UID, self.kitty_pid)
        self.addCleanup(self.receiver.close)

    def test_drain_keeps_only_the_latest_message_of_a_burst(self) -> None:
        for message in (b"first", b"second", b"third"):
            send_rows(UID, self.kitty_pid, message)

        self.assertEqual(self.receiver.drain(), b"third")
        self.assertIsNone(self.receiver.drain())

    def test_drain_without_messages_does_not_block(self) -> None:
        self.assertIsNone(self.receiver.drain())

    def test_the_largest_row_message_arrives_whole(self) -> None:
        # Under the unix datagram limit (net.core.wmem_default): a larger one would fail to send, never arrive.
        message = bytes(range(256)) * (MAX_MESSAGE_BYTES // 256) + b"x" * (MAX_MESSAGE_BYTES % 256)
        send_rows(UID, self.kitty_pid, message)
        self.assertEqual(self.receiver.drain(), message)

    def test_a_datagram_longer_than_any_row_message_is_refused(self) -> None:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.sendto(b"\x01\x00" + b"\0" * MAX_MESSAGE_BYTES, nudge_address(UID, self.kitty_pid))

        message = self.receiver.drain()

        self.assertIsNotNone(message)
        with self.assertRaises(RowMessageError):
            decode_rows(message or b"")

    def test_a_second_sidebar_for_the_same_kitty_cannot_listen(self) -> None:
        with self.assertRaises(OSError):
            RowReceiver(UID, self.kitty_pid)


if __name__ == "__main__":
    unittest.main()
