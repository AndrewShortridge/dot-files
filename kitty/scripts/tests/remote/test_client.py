"""The kitty remote-control client against an in-process fake kitty on an abstract socket."""

from __future__ import annotations

import itertools
import json
import socket
import threading
import time
import unittest
from collections.abc import Callable

from kitty_remote.client import (
    SUFFIX,
    KittyRemoteControl,
    RemoteControlError,
    encode,
    frame,
    socket_path,
)
from kitty_remote.fake_kitty import FakeKittyServer, reply_with, unused_address
from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow


def reply_in_pieces(*cuts: int) -> Callable[[socket.socket], None]:
    """Send a large ok response split at `cuts` (negative: from the end), pausing so each piece is its own read."""

    def reply(connection: socket.socket) -> None:
        whole = frame(json.dumps({"ok": True, "data": "x" * 100_000}).encode())
        bounds = [0, *(cut % len(whole) for cut in cuts), len(whole)]
        for start, end in itertools.pairwise(bounds):
            connection.sendall(whole[start:end])
            time.sleep(0.05)

    return reply


class EncodeTest(unittest.TestCase):
    def test_matches_the_bytes_kitten_at_sends(self) -> None:
        self.assertEqual(
            encode("close-window", {"match": "all"}, no_response=True),
            b'\x1bP@kitty-cmd{"cmd":"close-window","version":[0,26,0],"no_response":true,"payload":{"match":"all"}}\x1b\\',
        )


class KittyRemoteControlTest(unittest.TestCase):
    rc = KittyRemoteControl(timeout=0.5)

    def serve(self, reply: Callable[[socket.socket], object]) -> FakeKittyServer:
        kitty = FakeKittyServer(unused_address(), reply)
        self.addCleanup(kitty.close)
        return kitty

    def test_ls_sends_the_ls_command_and_decodes_the_json_string_tree(self) -> None:
        docked = window(4, user_vars={"kitty_sidebar": "1"})
        tree: list[OSWindow] = [
            os_window(1, tab(2, window(3, "dotfiles", active=True), active=True, docks=(docked,)), focused=True)
        ]
        kitty = self.serve(reply_with({"ok": True, "data": json.dumps(tree)}))
        self.assertEqual(self.rc.ls(kitty.address), tree)
        self.assertEqual(
            kitty.request,
            b'{"cmd":"ls","version":[0,26,0],"payload":{"output_format":"json"}}',
        )

    def test_action_sends_the_action_and_its_arguments_as_one_kitty_conf_string(self) -> None:
        cases = (
            (("new_tab",), b'"new_tab"'),
            (("goto_session", "~/w/a.kitty-session"), b'"goto_session ~/w/a.kitty-session"'),
        )
        for (name, *args), action in cases:
            with self.subTest(name=name):
                kitty = self.serve(reply_with({"ok": True}))
                self.assertIsNone(self.rc.action(kitty.address, name, *args))
                self.assertEqual(
                    kitty.request,
                    b'{"cmd":"action","version":[0,26,0],"payload":{"action":' + action + b"}}",
                )

    def test_an_action_kitty_rejects_raises_with_its_message(self) -> None:
        kitty = self.serve(reply_with({"ok": False, "error": "Unknown action: nope"}))
        with self.assertRaises(RemoteControlError) as raised:
            self.rc.action(kitty.address, "nope")
        self.assertEqual(str(raised.exception), "Unknown action: nope")

    def test_a_response_split_across_reads_is_reassembled(self) -> None:
        # Cut inside the prefix, inside the body, and between the terminator's two bytes.
        for cuts in ((5,), (50_000,), (-1,), (5, 50_000, -1)):
            with self.subTest(cuts=cuts):
                self.assertEqual(
                    self.rc.call(self.serve(reply_in_pieces(*cuts)).address, "get-text"),
                    "x" * 100_000,
                )

    def test_no_response_commands_do_not_wait_for_a_reply(self) -> None:
        kitty = self.serve(lambda _: None)
        self.assertIsNone(self.rc.call(kitty.address, "close-window", {"match": "all"}, no_response=True))
        kitty.close()
        self.assertEqual(json.loads(kitty.request)["no_response"], True)

    def test_close_window_closes_the_matching_windows(self) -> None:
        replies: tuple[tuple[bool, Callable[[socket.socket], object]], ...] = (
            (False, reply_with({"ok": True})),
            (True, lambda _: None),
        )
        for no_response, reply in replies:
            with self.subTest(no_response=no_response):
                kitty = self.serve(reply)
                self.rc.close_window(kitty.address, "id:7", no_response=no_response)
                kitty.close()
                request = json.loads(kitty.request)
                self.assertEqual((request["cmd"], request["payload"]), ("close-window", {"match": "id:7"}))

    def test_a_command_from_a_window_of_that_kitty_names_it(self) -> None:
        kitty = self.serve(reply_with({"ok": True, "data": "text"}))
        self.assertEqual(
            self.rc.call(kitty.address, "get-text", {"match": "state:overlay_parent"}, kitty_window_id=5), "text"
        )
        self.assertEqual(json.loads(kitty.request)["kitty_window_id"], 5)

    def test_a_command_names_no_window_unless_asked(self) -> None:
        kitty = self.serve(reply_with({"ok": True}))
        self.rc.call(kitty.address, "ls")
        self.assertNotIn("kitty_window_id", json.loads(kitty.request))

    def test_payload_text_cannot_terminate_the_frame_early(self) -> None:
        kitty = self.serve(reply_with({"ok": True}))
        self.assertIsNone(self.rc.call(kitty.address, "send-text", {"data": "text:\x1b\\exit\r"}))
        self.assertEqual(json.loads(kitty.request)["payload"], {"data": "text:\x1b\\exit\r"})

    def test_a_kitty_error_raises_with_its_message_and_traceback(self) -> None:
        kitty = self.serve(reply_with({"ok": False, "error": "nope", "tb": "trace"}))
        with self.assertRaises(RemoteControlError) as raised:
            self.rc.call(kitty.address, "nope")
        self.assertEqual(str(raised.exception), "nope")
        self.assertEqual(raised.exception.traceback, "trace")

    def test_a_reply_that_is_not_a_kitty_frame_is_a_connection_error(self) -> None:
        kitty = self.serve(lambda connection: connection.sendall(b'{"ok": true}' + SUFFIX))
        with self.assertRaises(ConnectionError):
            self.rc.call(kitty.address, "ls")

    def test_a_peer_that_closes_without_replying_is_a_connection_error(self) -> None:
        kitty = self.serve(lambda _: None)
        with self.assertRaises(ConnectionError):
            self.rc.call(kitty.address, "ls")

    def test_a_peer_that_never_replies_times_out(self) -> None:
        release = threading.Event()
        kitty = self.serve(lambda _: release.wait(2))
        self.addCleanup(release.set)  # runs before the join registered by serve
        with self.assertRaises(TimeoutError):
            self.rc.call(kitty.address, "ls")

    def test_is_listening_tells_a_bound_address_from_a_free_one(self) -> None:
        kitty = self.serve(lambda _: None)
        self.assertTrue(self.rc.is_listening(kitty.address))
        self.assertFalse(self.rc.is_listening(unused_address()))
        self.assertFalse(self.rc.is_listening("unix:/nonexistent/kitty-drawer-test"))


class SocketPathTest(unittest.TestCase):
    def test_maps_abstract_and_filesystem_addresses(self) -> None:
        self.assertEqual(socket_path("unix:@kitty-drawer-1000-drawer"), "\0kitty-drawer-1000-drawer")
        self.assertEqual(socket_path("unix:/tmp/kitty-5805"), "/tmp/kitty-5805")

    def test_rejects_non_unix_addresses(self) -> None:
        for address in ("tcp:localhost:12345", "/tmp/kitty-5805", "unix:"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                socket_path(address)


if __name__ == "__main__":
    unittest.main()
