"""Snapshot writer: a Workspace's tabs as a `.kitty-session` text kitty reads back as they were, every window a shell."""

from __future__ import annotations

import shlex
import unittest

from kitty_workspaces.snapshot_writer import HEADER, TabCapture, WindowCapture, snapshot_text

STATE = '{"class": "Tall", "main_bias": [0.6, 0.4]}'


def capture(
    *windows: WindowCapture,
    title: str | None = None,
    layout: str = "tall",
    active: int = 0,
    focused_at: float = 0.0,
) -> TabCapture:
    return TabCapture(
        title=title,
        layout=layout,
        enabled_layouts=("tall", "stack"),
        layout_state=STATE,
        windows=windows,
        active_window=active,
        last_focused_at=focused_at,
    )


def launches(text: str) -> list[list[str]]:
    """Every launch line, split as kitty splits it."""
    return [shlex.split(line)[1:] for line in text.splitlines() if line.startswith("launch")]


class SnapshotTextTest(unittest.TestCase):
    def test_a_tab_comes_back_with_its_layout_its_split_sizes_and_a_shell_per_window_in_its_directory(self) -> None:
        text = snapshot_text([capture(WindowCapture(4, "/src/a"), WindowCapture(7, "/src/b"), active=1)])

        self.assertEqual(
            text,
            "\n".join(
                (
                    HEADER,
                    "",
                    "new_tab",
                    "layout tall",
                    "enabled_layouts tall,stack",
                    f"set_layout_state {STATE}",
                    """launch 'kitty-unserialize-data={"id": 4}' --cwd=/src/a""",
                    """launch 'kitty-unserialize-data={"id": 7}' --cwd=/src/b""",
                    "focus",
                    "",
                    "focus_tab 0",
                    "",
                )
            ),
        )

    def test_equal_workspaces_give_equal_text(self) -> None:
        tabs = [capture(WindowCapture(1, "/a")), capture(WindowCapture(2, "/b"), title="logs")]

        self.assertEqual(snapshot_text(tabs), snapshot_text(list(tabs)))

    def test_windows_never_run_a_program_and_carry_no_user_vars(self) -> None:
        text = snapshot_text([capture(WindowCapture(1, "/a"))])

        (args,) = launches(text)
        self.assertEqual([arg for arg in args if not arg.startswith(("--cwd=", "kitty-unserialize-data="))], [])
        self.assertNotIn("ksession_skip", text)

    def test_a_layout_missing_from_the_enabled_ones_is_enabled_so_kitty_keeps_it(self) -> None:
        text = snapshot_text([capture(WindowCapture(1, "/a"), layout="splits")])

        self.assertIn("layout splits\nenabled_layouts tall,stack,splits\n", text)

    def test_only_a_title_the_user_set_is_written_on_one_line_with_dollars_kept(self) -> None:
        text = snapshot_text([capture(WindowCapture(1, "/a"), title="build\nlogs $HOME")])

        self.assertIn("\nnew_tab build logs $$HOME\n", text)

    def test_directories_kitty_would_expand_or_split_come_back_unchanged(self) -> None:
        for cwd, line_arg in (
            ("/tmp/my dir", "'--cwd=/tmp/my dir'"),
            ("/tmp/$HOME", "'--cwd=/tmp/$$HOME'"),
            ("/tmp/a\nb", "$'--cwd=/tmp/a\\u000ab'"),
        ):
            with self.subTest(cwd=cwd):
                (launch,) = (
                    line for line in snapshot_text([capture(WindowCapture(1, cwd))]).splitlines() if "launch" in line
                )
                self.assertTrue(launch.endswith(f" {line_arg}"), launch)

    def test_a_window_whose_directory_is_unknown_gets_none(self) -> None:
        self.assertEqual(
            launches(snapshot_text([capture(WindowCapture(1, ""))])), [['kitty-unserialize-data={"id": 1}']]
        )

    def test_the_most_recently_focused_tab_is_focused_and_empty_tabs_are_left_out(self) -> None:
        tabs = [
            capture(WindowCapture(1, "/a"), focused_at=5.0),
            capture(focused_at=9.0),
            capture(WindowCapture(2, "/b"), focused_at=7.0),
        ]

        text = snapshot_text(tabs)

        self.assertEqual(text.count("new_tab"), 2)
        self.assertTrue(text.endswith("\nfocus_tab 1\n"))


if __name__ == "__main__":
    unittest.main()
