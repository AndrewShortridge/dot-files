"""The level message v1 the launcher sends the Which-key popup's binary, and the level builder: one level of the chord
trie as the message the binary draws.

The Rust library's types are canonical (crates/which_key/src/level.rs); this module mirrors them, held to them by the
shared fixtures in crates/which_key/tests/fixtures/ (scripts/tests/which_key/test_level.py on this side,
crates/which_key/tests/contract.rs on the other). A level is one line of UTF-8 JSON with its version first: its title
(`which-key`, then the keys pressed so far) and its sections of rows in the Chord spec's order, keys already in
display form, so the binary knows nothing of tries or key names.

The pipe runs one way, so the binary reports through a kitty user var on its terminal (REPORT_VAR), one line of JSON
with its own version first, then a level it refused and why or, started traced, its trace stamps
(crates/which_key/src/report.rs); the launcher reads the version before anything else (read_report), so a binary of
another version is named as such whatever else it reports.

The level builder also leaves out the numbered rows beyond the live counts (the "Go to tab" rows beyond the tabs the
tab bar shows, the "Go to Workspace" rows beyond the open Workspaces) of the Target window's own OS window, read once
for each level it builds and never otherwise, so the binary knows nothing of counts either. Which rows are numbered
is the navigation reducer's filter's knowledge and the Chord spec's, not this module's.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from leader_chord.chords import ChordNode

VERSION: Final = 1
"""The message version both sides speak; the binary refuses a level of another one, naming both."""
TITLE: Final = "which-key"
"""Starts every level's title."""
REPORT_VAR: Final = "kitty_which_key"
"""The kitty user var the binary reports in: a level it refused, or its trace stamps (read_report)."""
_ENCODER: Final = json.JSONEncoder(ensure_ascii=False, separators=(",", ":"))

SectionRows = Sequence[tuple[str | None, Sequence[tuple[str, object, bool]]]]
"""A trie node's rows by section (kittens/chord_trie.py `sections`): each section's label, None for rows declared
without one, and its rows as (key name, description, whether it leads into a prefix)."""
LevelBuilder = Callable[[Sequence[str], ChordNode], "Level"]
"""A pending chord's level builder: the level of the node reached by the keys named first, its numbered rows
following the Target window's OS window (the chords' `level` with the Target window bound, leader_chord.launcher)."""
TargetLevelBuilder = Callable[[int, Sequence[str], ChordNode], "Level"]
"""The chords' `level` (leader_chord.chords.Chords): as LevelBuilder, for the Target window whose id comes first."""


@dataclass(frozen=True, slots=True)
class NumberedCounts:
    """What the numbered rows of a level may target, None where it is unknown: every row of that section then shows."""

    tabs: int | None
    """The tabs the tab bar shows, which `goto_tab N` numbers."""
    workspaces: int | None
    """The Workspaces open in the OS window, which `g N` numbers."""


UNKNOWN_COUNTS: Final = NumberedCounts(None, None)
"""Neither count known: every numbered row shows."""


CountSource = Callable[[int], NumberedCounts]
"""The live counts of the OS window holding the Target window with this id, read once for each level built for the
popup and never otherwise."""
NumberedFilter = Callable[[SectionRows, int | None, int | None], SectionRows]
"""Sections less the numbered rows beyond a tab count and a Workspace count, None showing all of a section's
(kittens/which_key_nav.py `filter_numbered_sections`)."""


@dataclass(frozen=True, slots=True)
class Row:
    """One key of the level."""

    key: str
    """In display form (`|`, `?`, `H`), without the `+` a group row shows."""
    desc: str
    """What the key runs, or a group row's group label."""
    group: bool
    """Whether the key leads into a prefix rather than running an action."""


@dataclass(frozen=True, slots=True)
class Section:
    """Rows the Chord spec puts in one section."""

    header: str | None
    """None for rows declared without a section."""
    rows: tuple[Row, ...]


@dataclass(frozen=True, slots=True)
class Level:
    """One level of the Leader chord to show."""

    title: str
    sections: tuple[Section, ...]


@dataclass(frozen=True, slots=True)
class OtherVersion:
    """The binary that refused the level speaks another message version than the launcher that sent it."""

    level: int
    """The level's version: the launcher's."""
    binary: int
    """The binary's version."""

    def why(self) -> str:
        """The mismatch in the binary's own words (crates/which_key/src/level.rs `LevelError`), naming both."""
        return f"level message version mismatch: level v{self.level}, kitty-which-key v{self.binary}"


@dataclass(frozen=True, slots=True)
class Refused:
    """The binary, of the launcher's version, refused the level: `error` says why (a malformed level, what is wrong)."""

    error: str


@dataclass(frozen=True, slots=True)
class Unreadable:
    """A report in REPORT_VAR the launcher cannot read: not JSON, or no version, or neither an error nor a trace where
    it expects them."""

    text: str


Refusal = OtherVersion | Refused | Unreadable
"""The binary's refusal of a level, as the launcher reads it (read_report): kitty's error window says something for
each."""


@dataclass(frozen=True, slots=True)
class TraceReport:
    """The binary's trace report: its stamps, each µs after the launcher's stamp on its command line."""

    started_us: int
    """The binary started."""
    ready_us: int
    """kitty had laid the overlay out."""
    first_frame_us: int
    """The first frame written."""


@dataclass(frozen=True, slots=True)
class UnreadableTrace:
    """A trace report (a `trace` part, of the launcher's version) whose stamps the launcher cannot read: the chord's
    line goes without the binary's stamps; the chord is unharmed."""

    text: str


Report = OtherVersion | Refused | TraceReport | UnreadableTrace | Unreadable
"""What the binary reports in REPORT_VAR, as the launcher reads it (read_report): a level it refused, or its trace
stamps."""


def read_report(text: str) -> Report:
    """The binary's report in the value `text` of REPORT_VAR: its version read before anything else, so another one is
    OtherVersion whatever else the report holds; never raises."""
    try:
        report: object = json.loads(text)
    except ValueError:
        return Unreadable(text)
    match report:
        case {"version": bool()}:
            return Unreadable(text)
        case {"version": int(version)} if version != VERSION:
            return OtherVersion(VERSION, version)
        case {"version": int(), "error": str(error)}:
            return Refused(error)
        case {
            "version": int(),
            "trace": {"started_us": int(started), "ready_us": int(ready), "first_frame_us": int(first_frame)},
        } if _counts(started, ready, first_frame):
            return TraceReport(started, ready, first_frame)
        case {"version": int(), "trace": object()}:
            return UnreadableTrace(text)
        case _:
            return Unreadable(text)


def _counts(*numbers: int) -> bool:
    """Whether every one of `numbers` is a count, none negative and none a JSON boolean."""
    return all(not isinstance(number, bool) and number >= 0 for number in numbers)


def encode(level: Level) -> bytes:
    """`level` as the binary reads it: one line of UTF-8 JSON, its version first, ending in a newline."""
    message = {
        "version": VERSION,
        "title": level.title,
        "sections": [
            {
                "header": section.header,
                "rows": [{"key": row.key, "desc": row.desc, "group": row.group} for row in section.rows],
            }
            for section in level.sections
        ],
    }
    return (_ENCODER.encode(message) + "\n").encode()


@dataclass(frozen=True, slots=True)
class LevelRows:
    """How the level builder reads a level's rows off a trie node: by section (`sections_of`), the numbered ones
    beyond the counts the source `counts` reads now left out (`numbered`), each key shown as `display` shows it."""

    sections_of: Callable[[ChordNode], SectionRows]
    numbered: NumberedFilter
    counts: CountSource
    display: Callable[[str], str]


def build_level(rows_of: LevelRows, target_window_id: int, keys: Sequence[str], node: ChordNode) -> Level:
    """The level of `node`, reached by the keys named `keys`: its rows as `rows_of` reads them, the counts read once
    for the OS window of the Target window `target_window_id`, under the title `which-key` followed by the keys
    pressed, each shown as `rows_of` shows a key."""
    display = rows_of.display
    counts = rows_of.counts(target_window_id)
    return Level(
        " ".join((TITLE, *map(display, keys))),
        tuple(
            Section(header, tuple(Row(display(key), str(desc), group) for key, desc, group in rows))
            for header, rows in rows_of.numbered(rows_of.sections_of(node), counts.tabs, counts.workspaces)
        ),
    )
