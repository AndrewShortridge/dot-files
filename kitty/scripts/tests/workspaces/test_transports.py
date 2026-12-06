"""Transports: the in-process one (kitty's own `kitten @` commands) and the socket one send the same thing."""

from __future__ import annotations

import json
import unittest
from dataclasses import dataclass, field

from kitty_remote.client import KittyRemoteControl
from kitty_remote.fake_kitty import FakeKittyServer, reply_with, unused_address
from kitty_remote.fake_tree import os_window, tab, window
from kitty_remote.tree import OSWindow
from kitty_workspaces.transports import BossTransport, SocketTransport

TREE: list[OSWindow] = [os_window(1, tab(2, window(3, "a", active=True), active=True), focused=True)]


@dataclass
class FakeRemoteControlBoss:
    """kitty's Boss.call_remote_control: `ls` answers the JSON string kitty's rc ls returns."""

    calls: list[tuple[str, ...]] = field(default_factory=list[tuple[str, ...]])

    def call_remote_control(self, self_window: None, args: tuple[str, ...]) -> object:
        self.calls.append(args)
        return json.dumps(TREE, indent=2) if args == ("ls",) else None


class BossTransportTest(unittest.TestCase):
    def test_ls_decodes_kittys_json_tree(self) -> None:
        self.assertEqual(BossTransport(FakeRemoteControlBoss()).ls(), TREE)

    def test_action_passes_the_whole_action_as_one_argument(self) -> None:
        boss = FakeRemoteControlBoss()
        BossTransport(boss).action("launch", "--type=os-window-dock", "'/a b/sidebar.py'")
        self.assertEqual(boss.calls, [("action", "launch --type=os-window-dock '/a b/sidebar.py'")])

    def test_close_window_matches_the_window_by_id(self) -> None:
        boss = FakeRemoteControlBoss()
        BossTransport(boss).close_window(7)
        self.assertEqual(boss.calls, [("close-window", "--match=id:7")])


class SocketTransportTest(unittest.TestCase):
    def transport(self, response: object) -> tuple[SocketTransport, FakeKittyServer]:
        server = FakeKittyServer(unused_address(), reply_with(response))
        self.addCleanup(server.close)
        return SocketTransport(server.address, KittyRemoteControl(timeout=0.5)), server

    def test_ls_reads_the_tree(self) -> None:
        transport, _ = self.transport({"ok": True, "data": json.dumps(TREE)})
        self.assertEqual(transport.ls(), TREE)

    def test_action_sends_the_action_string(self) -> None:
        transport, server = self.transport({"ok": True})
        transport.action("goto_session", "'./b c.kitty-session'")
        self.assertEqual(json.loads(server.request)["payload"], {"action": "goto_session './b c.kitty-session'"})

    def test_close_window_sends_close_window_matching_the_id(self) -> None:
        transport, server = self.transport({"ok": True})
        transport.close_window(7)
        request = json.loads(server.request)
        self.assertEqual((request["cmd"], request["payload"]), ("close-window", {"match": "id:7"}))


if __name__ == "__main__":
    unittest.main()
