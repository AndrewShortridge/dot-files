"""The kitty Drawer window adapter against a fake kitty server and a fake kitten."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.kitty_window import KittyDrawerWindow, drawer_address, log_path
from kitty_drawer.ports import DrawerStartError
from kitty_remote.fake_kitty import FakeKittyServer

UID = 4_000_000_000  # no real user: these Drawer addresses are free
GROUP = DrawerGroup(f"test-{os.getpid()}")


def fake_kitten(directory: Path, exit_status: int) -> Path:
    """A kitten that records its argv next to itself, complains on stderr, and exits with `exit_status`."""
    kitten = directory / "kitten"
    kitten.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > "$0.argv"\necho "kitten says {exit_status}" >&2\nexit {exit_status}\n'
    )
    kitten.chmod(0o755)
    return kitten


class NamesTest(unittest.TestCase):
    def test_the_address_carries_the_group_and_keeps_users_apart(self) -> None:
        group = DrawerGroup("ws.1")
        self.assertEqual(drawer_address(1000, group), "unix:@kitty-drawer-1000-ws.1")
        self.assertNotEqual(drawer_address(1000, group), drawer_address(1001, group))

    def test_the_log_lives_in_the_drawer_cache_directory(self) -> None:
        self.assertEqual(
            log_path(Path("/cache"), DrawerGroup("ws.1")),
            Path("/cache/kitty-drawer/ws.1.log"),
        )


class KittyDrawerWindowTest(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    def window(self, exit_status: int = 0) -> KittyDrawerWindow:
        return KittyDrawerWindow(str(fake_kitten(self.scratch, exit_status)), UID, self.scratch / "cache")

    def test_a_drawer_is_open_while_its_kitty_listens_and_closes_all_its_windows(
        self,
    ) -> None:
        kitty = FakeKittyServer(drawer_address(UID, GROUP), lambda _: None)
        self.addCleanup(kitty.close)
        window = self.window()
        self.assertTrue(window.is_open(GROUP))
        window.close(GROUP)
        kitty.close()
        request = json.loads(kitty.request)
        self.assertEqual((request["cmd"], request["payload"]), ("close-window", {"match": "all"}))

    def test_closing_a_drawer_that_already_exited_is_a_no_op(self) -> None:
        window = self.window()
        self.assertFalse(window.is_open(GROUP))
        window.close(GROUP)

    def test_open_starts_the_kitten_detached_on_the_groups_address_logging_to_the_groups_log(
        self,
    ) -> None:
        window = self.window()
        window.open(GROUP, ["tmux", "attach"])
        log = log_path(window.cache_home, GROUP)
        self.assertEqual(
            (self.scratch / "kitten.argv").read_text().splitlines(),
            [
                "quick-access-terminal",
                "--detach",
                "--detached-log",
                str(log),
                "--instance-group",
                GROUP.name,
                "--listen-on",
                drawer_address(UID, GROUP),
                "tmux",
                "attach",
            ],
        )
        self.assertEqual(log.read_text(), "kitten says 0\n")

    def test_a_failing_kitten_is_a_drawer_start_error_naming_the_log_that_has_its_output(
        self,
    ) -> None:
        window = self.window(exit_status=1)
        with self.assertRaises(DrawerStartError) as raised:
            window.open(GROUP, ["true"])
        self.assertEqual(raised.exception.log_path, log_path(window.cache_home, GROUP))
        self.assertEqual(raised.exception.log_path.read_text(), "kitten says 1\n")


if __name__ == "__main__":
    unittest.main()
