"""Row codec: the Workspace rows kitty pushes to its Sidebar, as one small binary message. Pure, no I/O.

A message is a version byte, a row count byte, then per row in Workspace
order its flags byte (bit 0: active, bit 1: Ad-hoc, no Workspace recipe), its
tab count (2 bytes, big-endian), the length of its name in bytes (1 byte),
the name in UTF-8, then its Repo status: a status byte (bit 0: the Workspace
has a Workspace repo, bit 1: linked worktree, bit 2: detached, bits 3-4:
dirty, bits 5-7: operation, both as repo_status numbers them), the length of
the branch label in bytes (1 byte) and the label in UTF-8. A row with no
Workspace repo has a status byte and a label length of 0. Last comes its
agent mark: the Agent state byte (0 for no mark, else the AgentState number,
1 working to 4 blocked) and the number of Agents in that state (1 byte,
capped at MAX_AGENT_COUNT; 0 with no mark). A row's index is its place in the
message, as Workspace order numbers rows 1, 2, 3, ...

At most MAX_ROWS rows of at most MAX_NAME_BYTES each go in a message, so a
message is never longer than MAX_MESSAGE_BYTES. Rows that do not fit (more
Workspaces, a longer name or more tabs) are never cut short: the message then
says only that they did not fit, and the Sidebar reads them from kitty itself.
A branch label longer than MAX_LABEL_BYTES is the one thing cut instead, at a
character boundary: it is only shown, and the Sidebar view cuts it anyway. An
agent count above MAX_AGENT_COUNT is carried as MAX_AGENT_COUNT.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from kitty_workspaces_agents import AgentState

from kitty_workspaces.agent_state import AgentMark
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.repo_status import Dirty, Operation, RepoStatus

VERSION: Final = 4
"""2 added the Ad-hoc flag, 3 the Repo status, 4 the agent mark; a Sidebar refusing another version reads kitty itself."""
MAX_ROWS: Final = 64
MAX_NAME_BYTES: Final = 255
MAX_LABEL_BYTES: Final = 255
MAX_TAB_COUNT: Final = 0xFFFF
MAX_AGENT_COUNT: Final = 0xFF
_HEADER_BYTES: Final = 2
"""Version, row count."""
_ROW_HEAD_BYTES: Final = 4
"""Flags, tab count (2 bytes), name length."""
_REPO_HEAD_BYTES: Final = 2
"""After the name: the status byte and the label length."""
_AGENT_BYTES: Final = 2
"""After the label: the Agent state byte and the agent count."""
_ACTIVE: Final = 0x01
_AD_HOC: Final = 0x02
_HAS_REPO: Final = 0x01
_LINKED_WORKTREE: Final = 0x02
_DETACHED: Final = 0x04
_DIRTY_SHIFT: Final = 3
_DIRTY_MASK: Final = 0x03
_OPERATION_SHIFT: Final = 5
_CONTINUATION: Final = 0x80
"""The top two bits of a UTF-8 byte that continues a character (0b10)."""
_DID_NOT_FIT: Final = 0xFF
"""The row count of a message whose rows did not fit."""
MAX_MESSAGE_BYTES: Final = _HEADER_BYTES + MAX_ROWS * (
    _ROW_HEAD_BYTES + MAX_NAME_BYTES + _REPO_HEAD_BYTES + MAX_LABEL_BYTES + _AGENT_BYTES
)
ROWS_DID_NOT_FIT: Final = bytes((VERSION, _DID_NOT_FIT))
"""The message saying the rows did not fit: the same bytes whatever the rows, so a Sidebar reads kitty on each one."""


class RowMessageError(ValueError):
    """A message that carries no rows this Sidebar can show: read them from kitty instead."""


def encode_rows(rows: Sequence[WorkspaceRow]) -> bytes:
    """The message carrying `rows`, which are in Workspace order; the "did not fit" message when they do not fit."""
    names = [row.name.encode() for row in rows]
    if (
        len(rows) > MAX_ROWS
        or any(len(name) > MAX_NAME_BYTES for name in names)
        or any(row.tab_count > MAX_TAB_COUNT for row in rows)
    ):
        return ROWS_DID_NOT_FIT
    message = bytearray((VERSION, len(rows)))
    for row, name in zip(rows, names, strict=True):
        message.append((_ACTIVE if row.is_active else 0) | (_AD_HOC if row.is_ad_hoc else 0))
        message += row.tab_count.to_bytes(2)
        message.append(len(name))
        message += name
        message.append(_status_byte(row.repo))
        label = b"" if row.repo is None else _label_bytes(row.repo.branch_label)
        message.append(len(label))
        message += label
        message += _agent_bytes(row.agent)
    return bytes(message)


def carried(mark: AgentMark | None) -> AgentMark | None:
    """`mark` as a row message carries it: its count at most MAX_AGENT_COUNT."""
    if mark is None or mark.count <= MAX_AGENT_COUNT:
        return mark
    return AgentMark(mark.state, MAX_AGENT_COUNT)


def _agent_bytes(mark: AgentMark | None) -> bytes:
    sent = carried(mark)
    if sent is None:
        return bytes(_AGENT_BYTES)
    return bytes((sent.state, sent.count))


def _status_byte(repo: RepoStatus | None) -> int:
    if repo is None:
        return 0
    return (
        _HAS_REPO
        | (_LINKED_WORKTREE if repo.linked_worktree else 0)
        | (_DETACHED if repo.detached else 0)
        | repo.dirty << _DIRTY_SHIFT
        | repo.operation << _OPERATION_SHIFT
    )


def _label_bytes(label: str) -> bytes:
    """`label` in UTF-8, cut to at most MAX_LABEL_BYTES before a character that would not fit whole."""
    encoded = label.encode()
    if len(encoded) <= MAX_LABEL_BYTES:
        return encoded
    end = MAX_LABEL_BYTES
    while encoded[end] & 0xC0 == _CONTINUATION:
        end -= 1
    return encoded[:end]


def decode_rows(message: bytes) -> tuple[WorkspaceRow, ...]:
    """The rows `message` carries; RowMessageError when it has another version, did not fit, or is malformed."""
    if len(message) < _HEADER_BYTES:
        raise RowMessageError(f"a message of {len(message)} bytes has no header")
    version, count = message[0], message[1]
    if version != VERSION:
        raise RowMessageError(f"row message version {version}, this Sidebar reads version {VERSION}")
    if count == _DID_NOT_FIT:
        raise RowMessageError("the rows did not fit in a message")
    if count > MAX_ROWS:
        raise RowMessageError(f"{count} rows, at most {MAX_ROWS} fit")
    rows: list[WorkspaceRow] = []
    offset = _HEADER_BYTES
    for index in range(1, count + 1):
        row, offset = _decode_row(message, offset, index)
        rows.append(row)
    if offset != len(message):
        raise RowMessageError(f"{len(message) - offset} bytes after the last row")
    return tuple(rows)


def _decode_row(message: bytes, offset: int, index: int) -> tuple[WorkspaceRow, int]:
    """Row `index` starting at `offset`, and the offset after it."""
    if offset + _ROW_HEAD_BYTES > len(message):
        raise RowMessageError(f"row {index} is cut short")
    flags, tab_count = message[offset], int.from_bytes(message[offset + 1 : offset + 3])
    name, offset = _text(message, offset + 3, f"the name of row {index}")
    if offset + _REPO_HEAD_BYTES > len(message):
        raise RowMessageError(f"the Repo status of row {index} is cut short")
    status = message[offset]
    label, offset = _text(message, offset + 1, f"the branch label of row {index}")
    if offset + _AGENT_BYTES > len(message):
        raise RowMessageError(f"the agent mark of row {index} is cut short")
    agent = _agent(message[offset], message[offset + 1], index)
    row = WorkspaceRow(
        name, index, bool(flags & _ACTIVE), tab_count, bool(flags & _AD_HOC), _repo(status, label, index), agent
    )
    return row, offset + _AGENT_BYTES


def _text(message: bytes, offset: int, what: str) -> tuple[str, int]:
    """The UTF-8 text whose length byte is at `offset`, and the offset after it."""
    end = offset + 1 + message[offset]
    if end > len(message):
        raise RowMessageError(f"{what} is cut short")
    try:
        return message[offset + 1 : end].decode(), end
    except UnicodeDecodeError as error:
        raise RowMessageError(f"{what} is not UTF-8") from error


def _agent(state_byte: int, count: int, index: int) -> AgentMark | None:
    try:
        state = AgentState(state_byte)
    except ValueError as error:
        raise RowMessageError(f"row {index} has an unknown Agent state {state_byte}") from error
    if state == AgentState.IDLE:
        if count:
            raise RowMessageError(f"row {index} has no agent mark but an agent count of {count}")
        return None
    if not count:
        raise RowMessageError(f"row {index} has an agent mark of no Agent")
    return AgentMark(state, count)


def _repo(status: int, label: str, index: int) -> RepoStatus | None:
    if not status & _HAS_REPO:
        if status or label:
            raise RowMessageError(f"row {index} has no Workspace repo but a Repo status")
        return None
    try:
        operation = Operation(status >> _OPERATION_SHIFT)
    except ValueError as error:
        raise RowMessageError(f"row {index} has an unknown operation {status >> _OPERATION_SHIFT}") from error
    return RepoStatus(
        label,
        detached=bool(status & _DETACHED),
        linked_worktree=bool(status & _LINKED_WORKTREE),
        operation=operation,
        dirty=Dirty(status >> _DIRTY_SHIFT & _DIRTY_MASK),
    )
