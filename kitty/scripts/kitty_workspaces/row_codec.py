"""Row codec: the Workspace rows kitty pushes to its Sidebar, as one small binary message. Pure, no I/O.

A message is a version byte, a row count byte, then per row in Workspace
order its flags byte (bit 0: active), its tab count (2 bytes, big-endian),
the length of its name in bytes (1 byte) and the name in UTF-8. A row's index
is its place in the message, as Workspace order numbers rows 1, 2, 3, ...

At most MAX_ROWS rows of at most MAX_NAME_BYTES each go in a message, so a
message is never longer than MAX_MESSAGE_BYTES. Rows that do not fit (more
Workspaces, a longer name or more tabs) are never cut short: the message then
says only that they did not fit, and the Sidebar reads them from kitty itself.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from kitty_workspaces.domain import WorkspaceRow

VERSION: Final = 1
MAX_ROWS: Final = 64
MAX_NAME_BYTES: Final = 255
MAX_TAB_COUNT: Final = 0xFFFF
_HEADER_BYTES: Final = 2
"""Version, row count."""
_ROW_BYTES: Final = 4
"""Flags, tab count (2 bytes), name length; the name follows."""
_ACTIVE: Final = 0x01
_DID_NOT_FIT: Final = 0xFF
"""The row count of a message whose rows did not fit."""
MAX_MESSAGE_BYTES: Final = _HEADER_BYTES + MAX_ROWS * (_ROW_BYTES + MAX_NAME_BYTES)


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
        return bytes((VERSION, _DID_NOT_FIT))
    message = bytearray((VERSION, len(rows)))
    for row, name in zip(rows, names, strict=True):
        message.append(_ACTIVE if row.is_active else 0)
        message += row.tab_count.to_bytes(2)
        message.append(len(name))
        message += name
    return bytes(message)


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
    start = offset + _ROW_BYTES
    if start > len(message):
        raise RowMessageError(f"row {index} is cut short")
    flags, tab_count = message[offset], int.from_bytes(message[offset + 1 : offset + 3])
    end = start + message[offset + 3]
    if end > len(message):
        raise RowMessageError(f"the name of row {index} is cut short")
    try:
        name = message[start:end].decode()
    except UnicodeDecodeError as error:
        raise RowMessageError(f"the name of row {index} is not UTF-8") from error
    return WorkspaceRow(name=name, index=index, is_active=bool(flags & _ACTIVE), tab_count=tab_count), end
