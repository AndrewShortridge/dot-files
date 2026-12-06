"""The tmux Drawer backend's attach argv: the backend contract the Drawer runs."""

from __future__ import annotations

import unittest

from kitty_drawer.domain import DrawerGroup
from kitty_drawer.tmux_backend import CONFIG, TmuxBackend, session_name


class AttachArgvTest(unittest.TestCase):
    def test_creates_or_attaches_the_group_session_on_the_private_server_with_its_own_config(
        self,
    ) -> None:
        argv = TmuxBackend("/bin/tmux").attach_argv(DrawerGroup("ws"), "/work/dir")
        self.assertEqual(
            argv,
            [
                "/bin/tmux",
                "-L",
                "kitty-drawer",
                "-f",
                str(CONFIG),
                "new-session",
                "-A",
                "-s",
                "drawer-ws",
                "-c",
                "/work/dir",
            ],
        )
        self.assertTrue(CONFIG.is_file())

    def test_runs_on_the_server_it_is_given(self) -> None:
        argv = TmuxBackend("tmux", server="private").attach_argv(DrawerGroup("ws"), "/")
        self.assertEqual(argv[1:3], ["-L", "private"])


class SessionNameTest(unittest.TestCase):
    def test_groups_tmux_would_merge_get_distinct_sessions(self) -> None:
        self.assertEqual(session_name(DrawerGroup("a.b")), "drawer-a+b")
        self.assertEqual(session_name(DrawerGroup("a_b")), "drawer-a_b")


if __name__ == "__main__":
    unittest.main()
