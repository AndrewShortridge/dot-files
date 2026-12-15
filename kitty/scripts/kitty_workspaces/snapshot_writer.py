"""Snapshot writer: one open Workspace's tabs as the text of its Workspace snapshot. Pure, no I/O.

A snapshot is a `.kitty-session` file that kitty opens with `goto_session`:
the same tabs in the same order, each with its layout, its split sizes (the
state of kitty's per-tab layout serializer) and the title the user set, and
every window in the directory it was in, running its Resumable program again
(resumable_programs: `nvim` on the same files, a coding agent with its resume
flag) or else a shell. The text depends only on what it is given, so an
unchanged Workspace gives the same text and is not written again. The one
user var written is the tab's Lasting tab id, as
`--var` on each of its windows' `launch` lines, so a restored tab carries the
id it had; no other window user var, the ksession skip var among them, is.

A Workspace recipe saved with `g s` is the same text in recipe mode
(`recipe_text`): no Lasting tab id and no OS window mark, because a recipe
starts its Workspace fresh, in one OS window, and two opens of one recipe
must not share ids.

kitty reads a session line by line, splits `launch` lines shell-style and
expands `$VAR` in titles and launch options, with `$$` a literal `$`
(kitty 0.51.1 session.py `parse_session`); the writer quotes for exactly that.
Each `launch` line carries the id the window has now (`kitty-unserialize-data`),
which the layout state refers to, so kitty can apply the state to the new windows.
A program to start again follows the options after `--`; kitty expands no
`$VAR` there, so its words are only quoted.

A tab that was in a later OS window group than the first (snapshot_index)
says so in a comment kitty skips, `# os_window <group>`, right after its
`new_tab` line; the restore reads it back with `tab_os_windows` and moves the
tab there, so a Workspace split over two OS windows comes back in both.
"""

from __future__ import annotations

import json
import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from kitty_workspaces.resumable_programs import NO_RESUMABLE_PROGRAMS, ResumableRules, resume_command

HEADER: Final = (
    "# Workspace snapshot kept by the Main kitty (kitty_workspaces.snapshot_writer); rewritten on every change."
)
RECIPE_HEADER: Final = (
    "# Workspace recipe saved with `g s` (kitty_workspaces.snapshot_writer); opening the Workspace starts it from this."
)
_UNSERIALIZE_FLAG: Final = "kitty-unserialize-data="
LASTING_TAB_ID_VAR: Final = "lasting_tab_id"
"""The user var each window of a Workspace tab in the Main kitty carries its tab's Lasting tab id in (lasting_tab_ids)."""
# kitty's str.splitlines() breaks a session line at any of these (session.py `session_line_break_pat`).
_LINE_BREAK: Final = re.compile("[\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029]")
# How kitty's ANSI-C quoting (`$'...'`) escapes control characters, line breaks, `\` and `'`.
_ANSI_C: Final = {c: f"\\u{c:04x}" for c in (*range(0x20), *range(0x7F, 0xA0), 0x2028, 0x2029)} | {
    ord("\\"): "\\\\",
    ord("'"): "\\'",
}
_OS_WINDOW_MARK: Final = "# os_window "


@dataclass(frozen=True, slots=True)
class WindowCapture:
    window_id: int
    """kitty's id of the window now; the tab's layout state refers to windows by it."""
    cwd: str
    """The directory its shell comes back in; '' when unknown (kitty then picks one)."""
    cmdline: tuple[str, ...] | None = None
    """The command line the window runs; None for a shell at its prompt. Only a Resumable program is written."""


@dataclass(frozen=True, slots=True)
class TabCapture:
    title: str | None
    """Only a title the user set; None lets kitty title the tab after its window."""
    layout: str
    enabled_layouts: tuple[str, ...]
    layout_state: str
    """kitty's per-tab layout serialization, as JSON."""
    windows: tuple[WindowCapture, ...]
    """One window per window group, in layout order."""
    active_window: int
    """Index into `windows` of the tab's active window."""
    last_focused_at: float
    """When a window of the tab last had focus; the most recent tab is the Workspace's active tab."""
    lasting_tab_id: str | None = None
    """The tab's Lasting tab id, written on each of its windows' `launch` lines; None writes none."""
    os_window: int = 0
    """The OS window group the tab was in (index into the snapshot index's groups)."""


def snapshot_text(tabs: Sequence[TabCapture], rules: ResumableRules = NO_RESUMABLE_PROGRAMS) -> str:
    """The `.kitty-session` text of a Workspace with `tabs`, in tab-bar order; tabs without windows are left out.

    Each window runs the command `rules` start again for its command line, or a shell.
    """
    return _session_text(HEADER, tabs, rules, recipe=False)


def recipe_text(tabs: Sequence[TabCapture], rules: ResumableRules) -> str:
    """The Workspace recipe text of a Workspace with `tabs`: as `snapshot_text`, without Lasting tab ids or OS window marks."""
    return _session_text(RECIPE_HEADER, tabs, rules, recipe=True)


def _session_text(header: str, tabs: Sequence[TabCapture], rules: ResumableRules, *, recipe: bool) -> str:
    kept = [tab for tab in tabs if tab.windows]
    lines = [header]
    for tab in kept:
        lines.extend(_tab_lines(tab, rules, recipe=recipe))
    if kept:
        active = max(range(len(kept)), key=lambda index: kept[index].last_focused_at)
        lines.extend(("", f"focus_tab {active}"))
    return "\n".join(lines) + "\n"


def _tab_lines(tab: TabCapture, rules: ResumableRules, *, recipe: bool) -> list[str]:
    title = None if tab.title is None else _LINE_BREAK.sub(" ", tab.title).strip()
    enabled = list(tab.enabled_layouts)
    if tab.layout not in enabled:
        # kitty falls back to the first enabled layout when the tab's own is not among them.
        enabled.append(tab.layout)
    lines = [
        "",
        f"new_tab {_literal(title)}" if title else "new_tab",
        f"layout {tab.layout}",
        f"enabled_layouts {','.join(enabled)}",
        f"set_layout_state {tab.layout_state}",
    ]
    if tab.os_window and not recipe:
        lines.insert(2, f"{_OS_WINDOW_MARK}{tab.os_window}")
    lasting_tab_id = None if recipe else tab.lasting_tab_id
    for index, window in enumerate(tab.windows):
        lines.append(_launch_line(window, lasting_tab_id, rules))
        if index == tab.active_window:
            lines.append("focus")
    return lines


def tab_os_windows(text: str) -> tuple[int, ...]:
    """The OS window group of each tab of the snapshot `text`, in tab order; 0 for a tab with no mark."""
    groups: list[int] = []
    for line in text.splitlines():
        if line == "new_tab" or line.startswith("new_tab "):
            groups.append(0)
        elif line.startswith(_OS_WINDOW_MARK) and groups and line[len(_OS_WINDOW_MARK) :].isdigit():
            groups[-1] = int(line[len(_OS_WINDOW_MARK) :])
    return tuple(groups)


def _launch_line(window: WindowCapture, lasting_tab_id: str | None, rules: ResumableRules) -> str:
    args = ["launch", _UNSERIALIZE_FLAG + json.dumps({"id": window.window_id})]
    if window.cwd:
        args.append(f"--cwd={_literal(window.cwd)}")
    if lasting_tab_id:
        args.append(f"--var={LASTING_TAB_ID_VAR}={_literal(lasting_tab_id)}")
    command = None if window.cmdline is None else resume_command(window.cmdline, rules)
    if command is not None:
        args.extend(("--", *command))
    return " ".join(_quoted(arg) for arg in args)


def _literal(text: str) -> str:
    """`text` as kitty gives it back after expanding `$VAR`."""
    return text.replace("$", "$$")


def _quoted(arg: str) -> str:
    """One shell-style argument on one session line; ANSI-C quoted when it holds a line break, as kitty does."""
    if _LINE_BREAK.search(arg) is None:
        return shlex.quote(arg)
    return "$'" + arg.translate(_ANSI_C) + "'"
