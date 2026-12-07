"""Snapshot files: in their own state directory, written atomically and only when their text changed."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kitty_workspaces.snapshot_files import INDEX_FILE, SnapshotFiles, snapshot_file_name, snapshots_dir


class SnapshotFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name) / "snapshots"
        self.files = SnapshotFiles(self.directory)

    def inode(self, name: str) -> int:
        return (self.directory / name).stat().st_ino

    def test_snapshots_live_under_the_state_home_never_in_the_config_dir(self) -> None:
        self.assertEqual(snapshots_dir({"XDG_STATE_HOME": "/state"}), Path("/state/kitty-workspaces/snapshots"))
        self.assertEqual(snapshots_dir({}), Path.home() / ".local/state/kitty-workspaces/snapshots")

    def test_a_snapshot_is_written_once_per_text(self) -> None:
        self.assertTrue(self.files.write_snapshot("beta proj", "one\n"))
        written = self.inode("beta proj.kitty-session")

        self.assertFalse(self.files.write_snapshot("beta proj", "one\n"))
        self.assertEqual(self.inode("beta proj.kitty-session"), written)

        self.assertTrue(self.files.write_snapshot("beta proj", "two\n"))
        self.assertEqual((self.directory / "beta proj.kitty-session").read_text(), "two\n")
        self.assertEqual(sorted(path.name for path in self.directory.iterdir()), ["beta proj.kitty-session"])

    def test_a_file_already_on_disk_with_the_same_text_is_not_rewritten(self) -> None:
        self.files.write_index("{}\n")
        written = self.inode(INDEX_FILE)

        again = SnapshotFiles(self.directory)

        self.assertFalse(again.write_index("{}\n"))
        self.assertEqual(self.inode(INDEX_FILE), written)
        self.assertEqual(again.read_index(), "{}\n")

    def test_a_removed_snapshot_is_gone_and_written_again_when_asked(self) -> None:
        self.files.write_snapshot("alpha", "one\n")

        self.files.remove_snapshot("alpha")
        self.files.remove_snapshot("alpha")

        self.assertIsNone(self.files.read_snapshot("alpha"))
        self.assertTrue(self.files.write_snapshot("alpha", "one\n"))
        self.assertEqual(self.files.read_snapshot("alpha"), "one\n")

    def test_no_index_reads_as_none(self) -> None:
        self.assertIsNone(self.files.read_index())

    def test_a_name_that_cannot_be_a_file_stem_gets_no_snapshot(self) -> None:
        for name in ("", ".", "..", "a/b", "a\0b", "x" * 250):
            with self.subTest(name=name):
                self.assertIsNone(snapshot_file_name(name))
                self.assertFalse(self.files.write_snapshot(name, "one\n"))
        self.assertFalse(self.directory.exists())


if __name__ == "__main__":
    unittest.main()
