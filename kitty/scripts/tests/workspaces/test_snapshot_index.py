"""Snapshot index: OS window groups, the Sidebar's group, the active Workspace, recency and Lasting tab ids
round-trip; a version-1 index reads as one OS window; unsupported or corrupt indexes are refused."""

from __future__ import annotations

import json
import unittest

from kitty_workspaces.kitty_read import KittyRead, TabRead
from kitty_workspaces.snapshot_index import (
    FORMAT_VERSION,
    OLDEST_READABLE,
    OSWindowGroup,
    SnapshotIndex,
    SnapshotIndexError,
    index_text,
    os_window_groups,
    parse_index,
)
from kitty_workspaces.snapshot_writer import TabCapture
from kitty_workspaces_recency import RecencyEntry

SPLIT = SnapshotIndex(
    (OSWindowGroup(("alpha", "beta proj")), OSWindowGroup(("beta proj", "gamma"), has_sidebar=True)),
    "gamma",
    recency={"alpha": RecencyEntry(3, 1), "closed": RecencyEntry(1, 4)},
    lasting_tab_ids={"alpha": ("a1",), "beta proj": ("b1", "b2")},
)


def document(**fields: object) -> str:
    base: dict[str, object] = {
        "version": FORMAT_VERSION,
        "min_version": FORMAT_VERSION,
        "os_windows": [{"workspaces": ["a", "b c"], "sidebar": True}],
        "active": "a",
    }
    return json.dumps(base | fields)


def tab(tab_id: int, workspace: str | None) -> TabRead:
    def capture(_reports: object) -> TabCapture:
        raise AssertionError("not captured")

    return TabRead(
        tab_id=tab_id,
        workspace=workspace,
        title=None,
        layout="tall",
        groups=((tab_id,),),
        active_group=0,
        is_active=False,
        capture=capture,
    )


class SnapshotIndexTest(unittest.TestCase):
    def test_an_index_reads_back_as_written(self) -> None:
        for index in (SPLIT, SnapshotIndex((OSWindowGroup(("alpha",)),), None), SnapshotIndex((), None)):
            with self.subTest(index=index):
                self.assertEqual(parse_index(index_text(index)), index)

    def test_a_split_workspace_is_in_both_groups_and_opens_once(self) -> None:
        self.assertEqual(parse_index(index_text(SPLIT)).workspaces, ("alpha", "beta proj", "gamma"))

    def test_equal_indexes_give_equal_text(self) -> None:
        reordered = SnapshotIndex(
            SPLIT.os_windows,
            SPLIT.active,
            recency=dict(reversed(list(SPLIT.recency.items()))),
            lasting_tab_ids=dict(reversed(list(SPLIT.lasting_tab_ids.items()))),
        )
        self.assertEqual(index_text(reordered), index_text(SPLIT))

    def test_a_version_1_index_reads_as_one_os_window_holding_the_sidebar(self) -> None:
        text = json.dumps({"version": 1, "min_version": 1, "workspaces": ["a", "b c"], "active": "b c"})

        self.assertEqual(parse_index(text), SnapshotIndex((OSWindowGroup(("a", "b c"), has_sidebar=True),), "b c"))

    def test_a_newer_index_is_read_while_its_minimum_version_is_supported(self) -> None:
        index = parse_index(document(version=FORMAT_VERSION + 1, future={"x": 1}))

        self.assertEqual(index, SnapshotIndex((OSWindowGroup(("a", "b c"), has_sidebar=True),), "a"))

    def test_an_index_outside_the_supported_versions_is_refused(self) -> None:
        for fields in ({"min_version": FORMAT_VERSION + 1}, {"version": OLDEST_READABLE - 1}):
            with self.subTest(fields=fields), self.assertRaises(SnapshotIndexError):
                parse_index(document(**fields))

    def test_a_corrupt_index_is_refused(self) -> None:
        group = {"workspaces": ["a"], "sidebar": False}
        for text in (
            "",
            '{"version": 2',
            "[1, 2]",
            document(version="2"),
            document(version=True),
            json.dumps({"version": 1, "min_version": 1, "active": None}),
            document(os_windows="a"),
            document(os_windows=[["a"]]),
            document(os_windows=[{"workspaces": ["a", 3], "sidebar": False}]),
            document(os_windows=[{"workspaces": ["a"]}]),
            document(os_windows=[{"workspaces": ["a", "a"], "sidebar": False}]),
            document(os_windows=[group | {"sidebar": True}, group | {"sidebar": True}]),
            document(active="gone"),
            document(active=3),
            document(recency=[]),
            document(recency={"a": {"activated_at": 1}}),
            document(recency={"a": {"activated_at": True, "count": 1}}),
            document(lasting_tab_ids={"a": "id"}),
            document(lasting_tab_ids={"gone": ["id"]}),
        ):
            with self.subTest(text=text), self.assertRaises(SnapshotIndexError):
                parse_index(text)


class OSWindowGroupsTest(unittest.TestCase):
    def test_groups_are_the_os_windows_with_a_workspace_tab_or_the_sidebar_in_order(self) -> None:
        read = KittyRead(
            os_windows=(
                (tab(1, None), tab(2, "alpha"), tab(3, "beta"), tab(4, "alpha")),
                (tab(5, None),),
                (tab(6, "beta"), tab(7, "gamma")),
                (tab(8, None),),
            ),
            active_os_window=0,
            sidebar_os_window=3,
        )

        self.assertEqual(
            os_window_groups(read, {"alpha", "beta", "gamma"}),
            (
                OSWindowGroup(("alpha", "beta")),
                OSWindowGroup(("beta", "gamma")),
                OSWindowGroup((), has_sidebar=True),
            ),
        )
        self.assertEqual(read.tab_groups(), {"alpha": (0, 0), "beta": (0, 1), "gamma": (1,)})

    def test_a_workspace_without_a_snapshot_is_left_out_of_its_group(self) -> None:
        read = KittyRead(os_windows=((tab(1, "alpha"), tab(2, "a/b")),), active_os_window=0)

        self.assertEqual(os_window_groups(read, {"alpha"}), (OSWindowGroup(("alpha",)),))


if __name__ == "__main__":
    unittest.main()
