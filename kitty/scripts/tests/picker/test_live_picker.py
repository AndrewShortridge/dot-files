"""Live Command palette tests: the kitten, the launcher and the installed kitty-picker in a private kitty.

Each test opens the palette over one of two panes the way the ctrl+shift+; map
does (the kitten through `action`: `send-key` reaches the program in a window,
never kitty's key maps), types into it and presses keys in it. kitty's remote
control cannot click, so the mouse is the terminal's SGR reports sent as text.
The palette closes on focus loss, so kitty's OS window gets compositor focus
first. A private kitty keeps its usage store in its own cache dir (its config
dir), and its row files and trace log in its own $XDG_RUNTIME_DIR (in its
config dir too). Needs the binary installed (`cargo install --path
crates/kitty_picker --root ~/.local`) and runs only with PICKER_LIVE=1 in a
Wayland session.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import ClassVar, Final, Self, cast

from drawer_live import private_drawer
from kitty_remote.live_testing import (
    REPO,
    KittyInstance,
    LiveKittyTestCase,
    open_which_key,
    poll,
    skip_unless_live,
    type_text,
    wait_until,
)
from picker_live import KITTEN, MARKER, open_picker, open_picker_asked, screen_lines, shows
from pickers.frecency import load
from pickers.json_object import JsonObject, parse_json
from pickers.launcher import BINARY, ROW_FILE_PREFIX, TRACE_LOG, usage_store
from pickers.protocol import ACCENT_SLOT, BORDER_SLOT, MATCH_SLOT, MUTED_SLOT, SELECTED_SLOT
from pickers.theme import LAUNCH_COLOURS
from which_key_live import checkout_ctrl_space, which_key_from_checkout

CONF: Final = ("map ctrl+shift+t new_tab_with_cwd",)
"""A direct key for a Command the Chord spec also binds (`␣ t`), as the user's kitty.conf has it."""
RUNTIME_DIR: Final = "runtime"
"""A private kitty's $XDG_RUNTIME_DIR, in its config dir: its row files and trace log never land in yours."""


class PrivateRuntimeKitty(KittyInstance):
    """A private kitty (KittyInstance.private: its kitty.conf lines and all) with its own $XDG_RUNTIME_DIR."""

    ENV: ClassVar[tuple[str, ...]] = ()
    """More of kitty's own environment, as `name=value`."""

    @classmethod
    @contextmanager
    def running(cls, argv: Sequence[str], address: str, config_dir: Path, log_name: str) -> Generator[Self]:
        """KittyInstance.running, $XDG_RUNTIME_DIR in `config_dir` (RUNTIME_DIR, made once) and ENV set; Wayland's
        socket is still found in the caller's runtime dir, WAYLAND_DISPLAY made a path to it."""
        runtime_dir = config_dir / RUNTIME_DIR
        runtime_dir.mkdir(mode=0o700, exist_ok=True)
        wayland = Path(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
        env = ["env", f"XDG_RUNTIME_DIR={runtime_dir}", f"WAYLAND_DISPLAY={wayland}", *cls.ENV]
        with super().running([*env, *argv], address, config_dir, log_name) as instance:
            yield instance


class _PaletteCase(LiveKittyTestCase):
    """A private kitty with two panes, the first one focused: the Target window."""

    def start_kitty(self) -> KittyInstance:
        return self.enterContext(PrivateRuntimeKitty.private(CONF, prefix="picker-live-"))

    def setUp(self) -> None:
        if not os.access(BINARY, os.X_OK):
            self.skipTest(f"{BINARY} is not installed")
        self.kitty = self.start_kitty()
        before = self.kitty.window_ids()
        self.kitty.action("launch", "--location=vsplit")
        other = self.kitty.opened_since(before)
        assert other is not None, "the second pane never opened"
        self.other = other
        (self.target,) = before
        self.kitty.focus_window(self.target)
        self.kitty.focus_os_window()
        self.runtime_dir = self.kitty.config_dir / RUNTIME_DIR
        self.row_files_before = set(self.runtime_dir.glob(f"{ROW_FILE_PREFIX}*"))
        self.usage = usage_store(self.kitty.config_dir / "cache", "commands")
        """The palette's usage store: in the private kitty's cache dir (live_testing keeps it in its config dir)."""

    def line_with(self, window_id: int, text: str) -> str | None:
        """The first line on screen holding `text`."""
        lines = screen_lines(self.kitty, window_id)
        return None if lines is None else next((line for line in lines if text in line), None)

    def new_row_files(self) -> set[Path]:
        return set(self.runtime_dir.glob(f"{ROW_FILE_PREFIX}*")) - self.row_files_before

    def selected(self, window_id: int) -> str | None:
        """The selected row's title: the row with the marker."""
        line = self.line_with(window_id, MARKER)
        if line is None:
            return None
        cells: list[str] = re.split(r"\s{2,}", line.split(MARKER, 1)[1].strip(), maxsplit=1)
        return cells[0]

    def selected_line(self, window_id: int, title: str) -> str:
        """The selected row's line, once `title` is selected."""
        self.assertEqual(poll(lambda: self.selected(window_id) if self.selected(window_id) == title else None), title)
        return self.line_with(window_id, MARKER) or ""

    def selected_other_than(self, window_id: int, *titles: str | None) -> str | None:
        """The selected row's title, once it is none of `titles`."""
        return poll(lambda: selected if (selected := self.selected(window_id)) not in (None, *titles) else None)

    def closes(self, window_id: int) -> None:
        """Window `window_id` closes, and only it."""
        self.assertTrue(wait_until(lambda: window_id not in self.kitty.window_ids()), "it stayed open")
        self.assertEqual(self.kitty.window_ids(), {self.target, self.other})

    def colours(self, window_id: int) -> dict[str, str]:
        """Window `window_id`'s colours, as `get-colors` names them."""
        text = cast("str", self.kitty.client.call(self.kitty.address, "get-colors", {"match": f"id:{window_id}"}))
        return dict(cast("tuple[str, str]", tuple(line.split(maxsplit=1))) for line in text.splitlines() if line)


@skip_unless_live("PICKER_LIVE")
class LiveCommandPaletteTest(_PaletteCase):
    def test_enter_on_close_window_closes_the_target_window_not_the_palette(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        size = self.kitty.size(palette)
        self.assertEqual(size[1], 17, "the frame, the input line, the divider, 12 rows and the footer")
        self.assertEqual(len(self.new_row_files()), 1)

        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, palette, "› close window")), self.kitty.screen_text(palette)
        )
        self.assertEqual(self.kitty.size(palette), size, "the box keeps its size while typing")
        self.kitty.press("enter", palette)

        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {self.other}), self.kitty.window_ids())
        self.assertEqual(self.new_row_files(), set())
        self.assertFalse((self.runtime_dir / TRACE_LOG).exists(), "kitty runs untraced: no trace log")
        self.assertLogClean(self.kitty)

    def test_esc_closes_with_nothing_run(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "› close window")))
        self.kitty.press("escape", palette)

        self.closes(palette)
        self.assertEqual(self.new_row_files(), set())
        self.assertLogClean(self.kitty)

    def test_ctrl_d_deletes_nothing_and_says_so(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        self.kitty.press("ctrl+d", palette)
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "nothing to delete here")))
        self.kitty.press("escape", palette)

        self.closes(palette)
        self.assertLogClean(self.kitty)

    def test_ctrl_j_and_ctrl_k_move_the_selection_and_wrap(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "› close window")))
        self.assertEqual(poll(lambda: self.selected(palette)), "close window")
        self.kitty.press("ctrl+j", palette)
        second = self.selected_other_than(palette, "close window")
        self.assertIsNotNone(second)
        self.kitty.press("ctrl+k", palette)
        self.kitty.press("ctrl+k", palette)
        last = self.selected_other_than(palette, second, "close window")
        self.assertIsNotNone(last, "ctrl+k from the first row wraps to the last")
        self.kitty.press("ctrl+n", palette)
        self.selected_line(palette, "close window")
        self.kitty.press("enter", palette)

        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {self.other}), self.kitty.window_ids())

    def test_focus_moving_to_another_pane_closes_with_nothing_run(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "› close window")))
        self.kitty.focus_window(self.other)  # as a click outside the box would

        self.closes(palette)
        self.assertEqual(self.new_row_files(), set())

    def test_a_chord_spec_leaf_shows_its_description_and_leader_keys(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "session picker")
        line = self.selected_line(palette, "session picker")
        self.assertRegex(line, r"session picker\s+␣ s\s+Sessions")
        self.assertTrue(
            poll(lambda: shows(self.kitty, palette, "picker_kitten.py sessions")), "the footer shows the raw action"
        )
        self.kitty.press("escape", palette)

    def test_a_command_bound_directly_and_by_the_leader_is_one_row_with_both_keys(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "'new_tab_with_cwd")
        line = poll(lambda: self.line_with(palette, "⌃⇧t ␣ t"))
        self.assertIsNotNone(line, self.kitty.screen_text(palette))
        self.assertIn("new tab", line or "")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "1/")), "one row matches")
        self.kitty.press("escape", palette)

    def test_an_unmapped_action_shows_no_keys_its_group_and_plain_help(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "copy and clear or interrupt")
        line = self.selected_line(palette, "copy and clear or interrupt")
        self.assertRegex(line, r"copy and clear or interrupt\s+—\s+Copy/paste")
        screen = self.kitty.screen_text(palette)
        self.assertIn("copy_and_clear_or_interrupt", screen)
        self.assertNotIn(":kbd:", screen)
        self.kitty.press("escape", palette)

    def test_the_box_keeps_the_pickers_look_whatever_kittys_theme(self) -> None:
        colours = {"background": 0xFFFFFF, "foreground": 0x000000}
        self.kitty.client.call(self.kitty.address, "set-colors", {"all": True, "configured": True, "colors": colours})
        palette = open_picker(self, self.kitty, "commands")
        drawn = self.colours(palette)
        slots = (BORDER_SLOT, ACCENT_SLOT, MUTED_SLOT, MATCH_SLOT, SELECTED_SLOT)
        names = ("foreground", "background", *(f"color{slot}" for slot in slots))
        self.assertEqual([f"--color={name}={drawn[name]}" for name in names], list(LAUNCH_COLOURS))
        self.kitty.press("escape", palette)

    def test_a_command_run_is_selected_first_on_the_next_open(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        first = poll(lambda: self.selected(palette))
        self.assertNotEqual(first, HARMLESS)
        type_text(self.kitty.address, f"'{HARMLESS_ACTION}")
        self.selected_line(palette, HARMLESS)
        self.kitty.press("enter", palette)
        self.closes(palette)
        self.assertTrue(wait_until(lambda: list(load(self.usage)) == [HARMLESS_ACTION]), "the run is recorded")

        palette = open_picker(self, self.kitty, "commands")
        self.selected_line(palette, HARMLESS)
        self.kitty.press("escape", palette)

    def test_pages_move_the_selection_and_ctrl_w_and_ctrl_u_edit_the_query(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        first = poll(lambda: self.selected(palette))
        assert first is not None, "no row is selected"
        self.kitty.press("page_down", palette)
        self.assertIsNotNone(self.selected_other_than(palette, first), "page down moved the selection")
        self.kitty.press("page_up", palette)
        self.selected_line(palette, first)

        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "› close window")))
        self.kitty.press("ctrl+w", palette)
        cut = poll(lambda: line if (line := self.line_with(palette, "› close")) and "window" not in line else None)
        self.assertIsNotNone(cut, self.kitty.screen_text(palette))
        self.kitty.press("ctrl+u", palette)
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, palette, "› Run a command…")), self.kitty.screen_text(palette)
        )
        self.kitty.press("escape", palette)
        self.closes(palette)

    def test_typing_go_to_finds_the_three_go_to_commands(self) -> None:
        """No "go to" Command is run here: their actions name the live config's kitten."""
        palette = open_picker(self, self.kitty, "commands")
        type_text(self.kitty.address, "go to")
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, "› go to")), self.kitty.screen_text(palette))
        missing = set(GO_TO)
        current = poll(lambda: self.selected(palette))
        for _ in range(GO_TO_PAGES):
            missing -= {title for title in missing if self.line_with(palette, f" {title} ") is not None}
            if not missing:
                break
            self.kitty.press("page_down", palette)
            current = self.selected_other_than(palette, current)
            if current is None:  # the last page
                break
        self.assertEqual(missing, set(), self.kitty.screen_text(palette))
        self.kitty.press("escape", palette)
        self.closes(palette)

    def test_the_wheel_scrolls_and_a_click_runs_the_row_clicked(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        first = poll(lambda: self.selected(palette))
        type_text(self.kitty.address, WHEEL_DOWN)
        self.assertIsNotNone(self.selected_other_than(palette, first), "the wheel pulled the selection along")

        type_text(self.kitty.address, f"'{HARMLESS_ACTION}")
        self.selected_line(palette, HARMLESS)
        type_text(self.kitty.address, click(FIRST_ROW_LINE))
        self.closes(palette)
        self.assertTrue(wait_until(lambda: HARMLESS_ACTION in load(self.usage)), "the click ran the row")

    def test_the_palettes_key_pressed_in_the_palette_closes_it(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        self.kitty.action("kitten", str(KITTEN), "commands")  # what ctrl+shift+; runs, over the focused palette
        self.closes(palette)
        self.assertEqual(self.new_row_files(), set())
        self.assertLogClean(self.kitty)

    def test_ctrl_space_question_mark_opens_the_palette(self) -> None:
        self.enterContext(checkout_ctrl_space())
        open_which_key(self.kitty, which_key_from_checkout(self.kitty))
        before = self.kitty.window_ids()
        type_text(self.kitty.address, "?")
        palette = self.kitty.opened_since(before, timeout_s=5)
        assert palette is not None, f"the palette never opened; kitty's log:\n{self.kitty.log.read_text()}"
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, palette, "Command palette")), self.kitty.screen_text(palette)
        )
        self.kitty.press("escape", palette)
        self.closes(palette)
        self.assertLogClean(self.kitty)


HARMLESS: Final = "scroll home"
HARMLESS_ACTION: Final = "scroll_home"
"""A Command that changes nothing in a fresh pane."""
FIRST_ROW_LINE: Final = 4
"""The first row's line in a full box, counted from 1 as the terminal reports it."""
GO_TO: Final = ("go to window", "go to tab", "go to workspace")
"""The Command palette's "go to" Commands' titles."""
GO_TO_PAGES: Final = 8
"""How many pages of matches the "go to" test reads at most: `go to` also matches the numbered Go to tab and Go to
Workspace sections' rows, which rank with the "go to" Commands."""
WHEEL_DOWN: Final = "\x1b[<65;10;4M"
"""The wheel turned down over the box, as the terminal reports it with SGR mouse reporting on."""


def click(line: int) -> str:
    """A left click on `line` of the box: the press and the release, as the terminal reports them."""
    return f"\x1b[<0;10;{line}M\x1b[<0;10;{line}m"


DRAWER_LINES: Final = 10


@skip_unless_live("PICKER_LIVE")
class LiveDrawerPaletteTest(_PaletteCase):
    """The palette in a Drawer: a private quick-access-terminal panel, 10 lines tall, too small for the box."""

    def start_kitty(self) -> KittyInstance:
        """The Drawer drawn with a private kitty's kitty.conf, in its own instance group so it never toggles yours."""
        host = self.enterContext(PrivateRuntimeKitty.private(CONF, prefix="picker-drawer-live-"))
        overrides = (f"lines={DRAWER_LINES}", "edge=bottom", "hide_on_focus_loss=no")
        group = f"picker-live-drawer-{os.getpid()}"
        return self.enterContext(private_drawer(host, PrivateRuntimeKitty, group, overrides))

    def test_the_box_clamps_to_the_tab_area_and_runs(self) -> None:
        palette = open_picker(self, self.kitty, "commands")
        _columns, lines = self.kitty.size(palette)
        self.assertLess(lines, DRAWER_LINES, "clamped to the tab area")
        type_text(self.kitty.address, "close window")
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, palette, "› close window")), self.kitty.screen_text(palette)
        )
        self.kitty.press("enter", palette)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {self.other}), self.kitty.window_ids())


WARM_UP: Final = REPO / "scripts" / "picker_warmup_watcher.py"
MS: Final = 1_000
"""Microseconds in a millisecond: the trace line's unit."""


class TracedKitty(PrivateRuntimeKitty):
    """A private kitty started with KITTY_PICKER_TRACE=1: kitty itself must have it (kitty.conf `env` reaches only
    its children), and KittyInstance.running drops the caller's KITTY_ variables."""

    ENV: ClassVar[tuple[str, ...]] = ("KITTY_PICKER_TRACE=1",)


def first_line(log: Path) -> JsonObject | None:
    """The first line of `log`, parsed; None until one is there whole."""
    try:
        with log.open("rb") as file:
            line = file.readline()
    except FileNotFoundError:
        return None
    if not line.endswith(b"\n"):
        return None
    value = parse_json(line.decode())
    assert isinstance(value, JsonObject), f"the trace line is {value!r}"
    return value


def number(line: JsonObject, name: str) -> int:
    value = line[name]
    assert isinstance(value, int), f"{name} is {value!r}"
    return value


def numbers(line: JsonObject, name: str) -> list[int]:
    value = line[name]
    assert isinstance(value, list), f"{name} is {value!r}"
    items = cast("list[object]", value)
    whole = [item for item in items if isinstance(item, int)]
    assert len(whole) == len(items), f"{name} is {value!r}"
    return whole


@skip_unless_live("PICKER_LIVE")
class LiveTraceTest(_PaletteCase):
    """The latency budgets, met: the first open after a traced kitty starts (with the start-up warm-up), its query
    and its run, as its trace line records them.

    The 16 ms run from the key press to the first frame is bounded from above by the kitten action's remote-control
    request, sent before the action runs as a key press would be."""

    def start_kitty(self) -> KittyInstance:
        return self.enterContext(TracedKitty.private((f"watcher {WARM_UP}", *CONF), prefix="picker-trace-live-"))

    def test_the_first_open_after_a_start_is_within_every_budget(self) -> None:
        log = self.runtime_dir / TRACE_LOG
        palette, asked = open_picker_asked(self, self.kitty, "commands")
        query = "close window"
        type_text(self.kitty.address, query)
        self.assertIsNotNone(poll(lambda: shows(self.kitty, palette, f"› {query}")), self.kitty.screen_text(palette))
        self.kitty.press("enter", palette)
        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {self.other}), self.kitty.window_ids())

        line = poll(lambda: first_line(log))
        assert line is not None, "no trace line"
        before_handler = (number(line, "start_ns") - asked) // 1_000
        first_frame = number(line, "first_frame_us")
        print(
            f"\ntrace: {json.dumps(line)}\nthe kitten action sent to the handler's start: {before_handler} µs; "
            f"to the first frame: {before_handler + first_frame} µs"
        )
        self.assertEqual((line["title"], line["end"]), ("Command palette", "run"))
        self.assertLessEqual(before_handler + first_frame, 16 * MS, "the key press to the first frame")
        self.assertLessEqual(number(line, "launcher_us"), 3 * MS, "the warm launcher, on the first open after a start")
        self.assertLessEqual(number(line, "exec_to_frame_us"), 5 * MS, "the binary's start to its first frame")
        keys = numbers(line, "keys_us")
        self.assertEqual(len(keys), len(query), "each key typed redrew")
        self.assertLessEqual(max(keys), 1 * MS, f"each keystroke to its frame, at {line['rows']} rows")
        self.assertLogClean(self.kitty)
