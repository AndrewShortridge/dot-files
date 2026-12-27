"""Protocol v4 between the launcher and `kitty-picker`: a typed mirror of the canonical Rust types (crates/picker/src/protocol.rs).

The launcher writes a RowFile (`encode`) to a file whose path is the binary's
only argument. The binary answers with replies, each a kitty user var named
REPLY_VAR whose value (kitty decodes the base64) `parse_reply` reads: any
number of Delete replies (only when the row file `deletes`), then at most one
Run or Failed.
The contract test (scripts/tests/picker/test_protocol.py, with
crates/picker/tests/contract.rs) holds the two sides to the same fixtures.
"""

from __future__ import annotations

import json
import operator
from dataclasses import dataclass
from typing import Final, TypeGuard

from kitty_float.last_built import LastBuilt

from pickers.json_object import JsonObject, parse_json

VERSION: Final = 4
REPLY_VAR: Final = "kitty_picker"
CHROME_LINES: Final = 5
"""A full box's lines that are not rows: top edge, input line, divider, footer, bottom edge (crates/picker/src/layout.rs)."""
BORDER_SLOT: Final = 232
"""The palette slots kitty-picker draws the Picker's look in (crates/picker/src/protocol.rs); the launcher sets each
for the overlay alone. This one: the frame and the divider."""
ACCENT_SLOT: Final = 233
"""The prompt and the selected row's marker."""
MUTED_SLOT: Final = 234
"""Cells, the footer, the placeholder, the match count and "No matches"."""
MATCH_SLOT: Final = 235
"""Characters the query matched."""
SELECTED_SLOT: Final = 236
"""The selected row's background."""


@dataclass(frozen=True, slots=True)
class Field:
    """One piece of text on a row, and whether the query matches it (and its matches are highlighted)."""

    text: str
    search: bool = False


@dataclass(frozen=True, slots=True)
class Row:
    """One row the Picker lists.

    Its title on the left, the first field the query matches; muted cells on
    the right, kept whole while the title is cut; a muted footer shown while it
    is selected, its last field kept whole while the ones before it are cut.
    """

    title: str
    cells: tuple[Field, ...] = ()
    footer: tuple[Field, ...] = ()
    frecency: int = 0
    """0 when never run, higher when more frecent; only breaks ties between equal match scores."""


@dataclass(frozen=True, slots=True)
class Trace:
    """The launcher's part of one open's trace (KITTY_PICKER_TRACE=1): CLOCK_MONOTONIC stamps in nanoseconds, and
    the trace log the binary appends the open's line to."""

    start: int
    """When the launcher's handler started."""
    ready: int
    """When the rows were built, right before the row file is written."""
    log: str


@dataclass(frozen=True, slots=True)
class RowFile:
    """Everything the binary needs for one open: the Picker's name, the input line's placeholder and the rows."""

    title: str
    rows: tuple[Row, ...]
    placeholder: str = ""
    version: int = VERSION
    trace: Trace | None = None
    """Present only while the trace is on; optional both ways, so it needs no new protocol version."""
    deletes: bool = False
    """Whether the Picker source deletes rows (source.DeletingSource): only then does `ctrl+d` delete one."""


@dataclass(frozen=True, slots=True)
class Run:
    """Run row `row` of the row file (its index there, not in the filtered view)."""

    row: int


@dataclass(frozen=True, slots=True)
class Delete:
    """Delete row `row` of the row file (its index there, not in the filtered view); the Picker stays open."""

    row: int


@dataclass(frozen=True, slots=True)
class Failed:
    """The binary could not show the Picker; `message` says why."""

    message: str


class ProtocolError(ValueError):
    """A reply that is not a reply of this version."""


def encode(row_file: RowFile) -> str:
    """The row file as the binary reads it: one line of UTF-8 JSON, its rows last."""
    head: dict[str, object] = {
        "version": row_file.version,
        "title": row_file.title,
        "placeholder": row_file.placeholder,
        "deletes": row_file.deletes,
    }
    if (trace := row_file.trace) is not None:
        head["trace"] = {"start": trace.start, "ready": trace.ready, "log": trace.log}
    return f'{_ENCODER.encode(head)[:-1]},"rows":{_last_rows.get(row_file.rows, _rows_json)}}}\n'


_ENCODER: Final = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))
_last_rows: LastBuilt[tuple[Row, ...], str] = LastBuilt(operator.is_)
"""The rows last encoded and their JSON. Rows are immutable, and holding them keeps their identity from being reused,
so the same rows object always has the same JSON: an open over the rows of the last one (a Picker source that reuses
them) skips about 0.8 ms of encoding."""


def _rows_json(rows: tuple[Row, ...]) -> str:
    return _ENCODER.encode(
        [
            {"title": row.title, "cells": _fields(row.cells), "footer": _fields(row.footer), "frecency": row.frecency}
            for row in rows
        ]
    )


def _fields(fields: tuple[Field, ...]) -> list[dict[str, str | bool]]:
    return [{"text": field.text, "search": field.search} for field in fields]


def parse_reply(text: str) -> Run | Delete | Failed:
    """The reply in the user var's decoded value; raises ProtocolError when it is not a reply of this version."""
    try:
        fields = parse_json(text)
    except json.JSONDecodeError as error:
        raise ProtocolError(f"malformed reply from kitty-picker {text!r}: {error}") from error
    if not isinstance(fields, JsonObject):
        raise ProtocolError(f"malformed reply from kitty-picker {text!r}")
    version = fields.get("version")
    if version != VERSION:
        raise ProtocolError(f"protocol version mismatch: kitty-picker v{version}, launcher v{VERSION}")
    match fields:
        case {"run": row} if _row(row):
            return Run(row)
        case {"delete": row} if _row(row):
            return Delete(row)
        case {"error": str(message)}:
            return Failed(message)
        case _:
            raise ProtocolError(f"malformed reply from kitty-picker {text!r}")


def _row(value: object) -> TypeGuard[int]:
    """Whether a reply's `value` is a row index: an int, not a bool, and not negative."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0
