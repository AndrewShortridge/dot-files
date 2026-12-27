"""Row codec: the rows kitty pushes to its Sidebar survive the trip, stay within a fixed size, and say when they cannot."""

from __future__ import annotations

import itertools
import unittest
from dataclasses import replace

from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus
from kitty_workspaces.row_codec import (
    MAX_AGENT_COUNT,
    MAX_LABEL_BYTES,
    MAX_MESSAGE_BYTES,
    MAX_NAME_BYTES,
    MAX_ROWS,
    ROWS_DID_NOT_FIT,
    VERSION,
    RowMessageError,
    decode_rows,
    encode_rows,
)
from kitty_workspaces_agents import AgentState

MARKED_STATES = [state for state in AgentState if state != AgentState.IDLE]
"""Every Agent state a mark can have: `idle` folds to no mark."""


def rows(*names: str, active: str | None = None, tab_count: int = 1) -> tuple[WorkspaceRow, ...]:
    return tuple(
        WorkspaceRow(name=name, index=index, is_active=name == active, tab_count=tab_count)
        for index, name in enumerate(names, start=1)
    )


def with_label(label: str) -> tuple[WorkspaceRow, ...]:
    return (WorkspaceRow("alpha", 1, True, 1, repo=RepoStatus(label)),)


class RoundTripTest(unittest.TestCase):
    def test_rows_come_back_equal(self) -> None:
        cases = {
            "no Workspace": (),
            "one, active": rows("alpha", active="alpha"),
            "none active": rows("alpha", "beta proj", "gamma"),
            "names of any script": rows("ünïcødé", "日本語", "a b\tc", active="日本語"),
            "tab counts": tuple(WorkspaceRow(f"w{n}", n, n == 2, n * 300) for n in range(1, 4)),
            "Repo statuses": (
                WorkspaceRow("alpha", 1, True, 2, repo=RepoStatus("main")),
                WorkspaceRow("beta", 2, False, 1),
                WorkspaceRow("gamma", 3, False, 1, is_ad_hoc=True, repo=RepoStatus("feature/ünï-日本")),
            ),
            "agent marks": (
                WorkspaceRow("alpha", 1, True, 2, agent=AgentMark(AgentState.BLOCKED, 1)),
                WorkspaceRow("beta", 2, False, 1),
                WorkspaceRow("gamma", 3, False, 1, repo=RepoStatus("main"), agent=AgentMark(AgentState.DONE, 3)),
            ),
        }
        for name, sent in cases.items():
            with self.subTest(name):
                self.assertEqual(decode_rows(encode_rows(sent)), sent)

    def test_every_repo_status_comes_back_equal(self) -> None:
        statuses = [
            RepoStatus("a1b2c3d", detached=detached, linked_worktree=linked, operation=operation, dirty=dirty)
            for linked, detached, dirty, operation in itertools.product((False, True), (False, True), Dirty, Operation)
        ]
        self.assertEqual(len(statuses), 96)
        for status in statuses:
            sent = (WorkspaceRow("alpha", 1, True, 1, repo=status), WorkspaceRow("beta", 2, False, 1))
            with self.subTest(status=status):
                self.assertEqual(decode_rows(encode_rows(sent)), sent)

    def test_every_agent_state_and_count_comes_back_equal(self) -> None:
        for state, count in itertools.product(MARKED_STATES, (1, 2, 254, MAX_AGENT_COUNT)):
            sent = (
                WorkspaceRow("alpha", 1, True, 1, agent=AgentMark(state, count)),
                WorkspaceRow("beta", 2, False, 1),
                WorkspaceRow("gamma", 3, False, 1, is_ad_hoc=True, repo=RepoStatus("m"), agent=AgentMark(state, count)),
            )
            with self.subTest(state=state, count=count):
                self.assertEqual(decode_rows(encode_rows(sent)), sent)

    def test_a_count_above_the_cap_comes_back_as_the_cap(self) -> None:
        sent = (WorkspaceRow("alpha", 1, True, 1, agent=AgentMark(AgentState.WORKING, 300)),)
        (row,) = decode_rows(encode_rows(sent))
        self.assertEqual(row.agent, AgentMark(AgentState.WORKING, MAX_AGENT_COUNT))

    def test_the_agent_mark_ends_the_row_as_kittys_urgency_and_the_count(self) -> None:
        cases = {
            "no mark": (None, bytes([0, 0])),
            "working": (AgentMark(AgentState.WORKING, 2), bytes([1, 2])),
            "done": (AgentMark(AgentState.DONE, 1), bytes([2, 1])),
            "error": (AgentMark(AgentState.ERROR, 3), bytes([3, 3])),
            "blocked": (AgentMark(AgentState.BLOCKED, 1), bytes([4, 1])),
        }
        for name, (mark, agent_bytes) in cases.items():
            sent = (WorkspaceRow("a", 1, True, 1, agent=mark),)
            # header; flags, tab count, name length, name; status byte, label length; agent state, agent count
            message = bytes([VERSION, 1, 0x01, 0, 1, 1]) + b"a" + bytes([0, 0]) + agent_bytes
            with self.subTest(name):
                self.assertEqual(encode_rows(sent), message)
                self.assertEqual(decode_rows(message), sent)

    def test_the_operation_is_in_bits_5_to_7_of_the_status_byte(self) -> None:
        for operation in Operation:
            with self.subTest(operation=operation):
                message = encode_rows((WorkspaceRow("alpha", 1, True, 1, repo=RepoStatus("m", operation=operation)),))
                status_byte = message[2 + 4 + len("alpha")]  # after the message head, the row head and the name
                self.assertEqual(status_byte, 0x01 | operation << 5)

    def test_dirty_is_in_bits_3_and_4_of_the_status_byte(self) -> None:
        for dirty in Dirty:
            with self.subTest(dirty=dirty):
                message = encode_rows((WorkspaceRow("alpha", 1, True, 1, repo=RepoStatus("m", dirty=dirty)),))
                status_byte = message[2 + 4 + len("alpha")]  # after the message head, the row head and the name
                self.assertEqual(status_byte, 0x01 | dirty << 3)
                self.assertEqual(decode_rows(message)[0].repo, RepoStatus("m", dirty=dirty))

    def test_the_worktree_and_detached_bits_sit_where_the_sidebar_reads_them(self) -> None:
        cases = {
            "a linked worktree": (RepoStatus("m", linked_worktree=True), 0x03),
            "a detached linked worktree": (RepoStatus("m", detached=True, linked_worktree=True), 0x07),
            "a detached main checkout": (RepoStatus("m", detached=True), 0x05),
        }
        for name, (status, status_byte) in cases.items():
            sent = (WorkspaceRow("a", 1, True, 1, repo=status),)
            # header; flags, tab count, name length, name; status byte, label length, label
            message = bytes([VERSION, 1, 0x01, 0, 1, 1]) + b"a" + bytes([status_byte, 1]) + b"m" + bytes([0, 0])
            with self.subTest(name):
                self.assertEqual(encode_rows(sent), message)
                self.assertEqual(decode_rows(message), sent)

    def test_the_largest_rows_that_fit_come_back_equal(self) -> None:
        names = [f"{n:02d}" + "é" * ((MAX_NAME_BYTES - 2) // 2) + "x" for n in range(MAX_ROWS)]
        sent = rows(*names, active=names[-1], tab_count=0xFFFF)
        self.assertEqual({len(name.encode()) for name in names}, {MAX_NAME_BYTES})
        self.assertEqual(decode_rows(encode_rows(sent)), sent)


class LabelCutTest(unittest.TestCase):
    def test_a_label_longer_than_the_cap_is_cut_at_a_character_boundary(self) -> None:
        cases = {
            "ASCII": "x" * 300,
            "inside a 2-byte character": "é" * 200,
            "inside a 4-byte character": "😀" * 70,
            "between 3-byte characters": "日" * 100,
        }
        for name, label in cases.items():
            with self.subTest(name):
                (row,) = decode_rows(encode_rows(with_label(label)))
                cut = row.repo.branch_label if row.repo else ""
                self.assertTrue(label.startswith(cut))
                self.assertLessEqual(len(cut.encode()), MAX_LABEL_BYTES)
                self.assertGreater(len(cut.encode()), MAX_LABEL_BYTES - 4, "cut further than one character")
                self.assertEqual(row, replace(with_label(label)[0], repo=RepoStatus(cut)))

    def test_a_label_that_fits_is_not_cut(self) -> None:
        label = "é" * (MAX_LABEL_BYTES // 2) + "x"
        self.assertEqual(decode_rows(encode_rows(with_label(label))), with_label(label))


class SizeTest(unittest.TestCase):
    def test_the_maximum_message_size_is_pinned(self) -> None:
        # A version and a count byte, then 64 rows of a flags byte, two tab-count bytes, a length byte, 255 name bytes,
        # a Repo status byte, a length byte, 255 branch label bytes, an Agent state byte and an agent count byte. Far
        # under a datagram's limit (test_nudge sends one this size for real).
        self.assertEqual(MAX_MESSAGE_BYTES, 2 + 64 * (1 + 2 + 1 + 255 + 1 + 1 + 255 + 1 + 1))
        self.assertEqual(MAX_MESSAGE_BYTES, 33154)

    def test_the_largest_message_is_exactly_the_maximum_size(self) -> None:
        sent = tuple(
            replace(row, repo=RepoStatus("y" * 300), agent=AgentMark(AgentState.BLOCKED, 300))
            for row in rows(*(f"{n:03d}" + "x" * (MAX_NAME_BYTES - 3) for n in range(MAX_ROWS)), tab_count=0xFFFF)
        )
        self.assertEqual(len(encode_rows(sent)), MAX_MESSAGE_BYTES)


class RowCapTest(unittest.TestCase):
    def assertDidNotFit(self, sent: tuple[WorkspaceRow, ...]) -> None:
        message = encode_rows(sent)
        self.assertLessEqual(len(message), MAX_MESSAGE_BYTES)
        with self.assertRaisesRegex(RowMessageError, "did not fit"):
            decode_rows(message)

    def test_more_rows_than_the_cap_are_never_cut_short(self) -> None:
        self.assertDidNotFit(rows(*(f"w{n}" for n in range(MAX_ROWS + 1))))

    def test_a_name_longer_than_the_cap_is_never_cut_short(self) -> None:
        self.assertDidNotFit(rows("alpha", "é" * 128))

    def test_more_tabs_than_the_count_holds_are_never_cut_short(self) -> None:
        self.assertDidNotFit(rows("alpha", tab_count=0x10000))


class RefusedTest(unittest.TestCase):
    def test_an_unknown_version_is_refused(self) -> None:
        message = encode_rows(rows("alpha", active="alpha"))
        for version in (0, 2, VERSION - 1, VERSION + 1, 0xFF):
            with self.subTest(version=version), self.assertRaisesRegex(RowMessageError, "version"):
                decode_rows(bytes([version]) + message[1:])

    def test_a_message_of_the_previous_version_is_refused(self) -> None:
        # Version 3: one active row `a` of 1 tab with no Workspace repo, which ends at its branch label.
        version_3 = bytes([3, 1, 0x01, 0, 1, 1]) + b"a" + bytes([0, 0])
        with self.assertRaisesRegex(RowMessageError, "row message version 3"):
            decode_rows(version_3)

    def test_a_malformed_message_is_refused(self) -> None:
        good = encode_rows(rows("alpha", "beta"))
        with_repo = encode_rows(with_label("main"))
        one_row = bytes([VERSION, 1, 0, 0, 1])  # header, flags, tab count; then the name's length
        no_mark = bytes([0, 0])
        cases = {
            "empty": b"",
            "no count": bytes([VERSION]),
            "more rows than the cap": bytes([VERSION, MAX_ROWS + 1]),
            "a row cut short": good[:4],
            "a name cut short": one_row + bytes([5]) + b"ab",
            "a Repo status cut short": good[:-3],
            "a branch label cut short": with_repo[:-3],
            "an agent mark cut short": good[:-1],
            "bytes after the last row": good + b"\0",
            "a name not UTF-8": one_row + bytes([1, 0xFF, 0, 0]) + no_mark,
            "a branch label not UTF-8": one_row + bytes([1, ord("a"), 1, 1, 0xFF]) + no_mark,
            "operation 6": one_row + bytes([1, ord("a"), 0x01 | 6 << 5, 1, ord("m")]) + no_mark,
            "operation 7": one_row + bytes([1, ord("a"), 0x01 | 7 << 5, 1, ord("m")]) + no_mark,
            "a Repo status without a Workspace repo": one_row + bytes([1, ord("a"), 0x04, 0]) + no_mark,
            "a branch label without a Workspace repo": one_row + bytes([1, ord("a"), 0, 1, ord("m")]) + no_mark,
            "Agent state 5": one_row + bytes([1, ord("a"), 0, 0, 5, 1]),
            "an agent mark of no Agent": one_row + bytes([1, ord("a"), 0, 0, AgentState.BLOCKED, 0]),
            "an agent count without a mark": one_row + bytes([1, ord("a"), 0, 0, 0, 1]),
            "longer than any message": bytes([VERSION, 0]) + b"\0" * MAX_MESSAGE_BYTES,
        }
        for name, message in cases.items():
            with self.subTest(name), self.assertRaises(RowMessageError):
                decode_rows(message)

    def test_the_did_not_fit_message_is_unchanged(self) -> None:
        message = encode_rows(rows(*(f"w{n}" for n in range(MAX_ROWS + 1))))
        self.assertEqual(message, bytes([VERSION, 0xFF]))
        self.assertEqual(message, ROWS_DID_NOT_FIT)


if __name__ == "__main__":
    unittest.main()
