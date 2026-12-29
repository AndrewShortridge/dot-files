"""The launcher over the float host's fake kitty: opening, the reply, running against the Target window, failures."""

from __future__ import annotations

import dataclasses
import os
import stat
import unittest
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager, nullcontext
from functools import partial
from pathlib import Path

from float_fakes import (
    OTHER_PANE_ID,
    PANE_ID,
    ActionRunningBoss,
    AsItRan,
    Kitty,
    as_it_runs,
    box_at_top_centre,
)
from kitty_float.geometry import CellSize
from kitty_float.host import FLOAT_MARK, GAVE_WAY_MARK, KittyWindow, LeaderChordTarget, leader_chord_target
from kitty_float.protocol import BoxSize
from kitty_float.spawn import INSTALL
from kitty_workspaces.fakes import FakeWorkspaces, snapshot
from picker_fakes import (
    HOME,
    NOW,
    FakeKittyWindow,
    FakeLoadingTabs,
    FakeTabManager,
    FloatHost,
    LoadingBoss,
    SessionsBoss,
    TabsBoss,
    WindowsBoss,
    delete_reply,
    fake_loader,
    kitty_tab,
    places_under,
    run_reply,
)
from pickers.commands import CHORD_SPEC, Command, Commands, load_chord_spec
from pickers.frecency import Use, load, save
from pickers.launcher import (
    SOURCES,
    TRACE_LOG,
    Tracing,
    World,
    open_picker,
    palette_size,
    usage_name,
    usage_store,
)
from pickers.protocol import REPLY_VAR, VERSION, RowFile, Trace, encode
from pickers.session_load import PLACEHOLDER as LOAD_PLACEHOLDER
from pickers.session_load import TITLE as LOAD_TITLE
from pickers.sessions import PLACEHOLDER as SESSIONS_PLACEHOLDER
from pickers.sessions import TITLE as SESSIONS_TITLE
from pickers.sessions import SessionPicker
from pickers.source import Opening, PickerSource
from pickers.tabs import TabPicker
from pickers.theme import LAUNCH_COLOURS
from pickers.windows import WindowPicker
from pickers.workspaces import WorkspacePicker

GO_TO_WORKSPACE = "kitten /home/andrew/.config/kitty/scripts/picker_kitten.py workspaces"
"""The action of `ctrl+space > g o` (the Chord spec's `g o`): the Workspace picker's key."""


COMMANDS = (
    Command("close window", "Windows", ("⌃⇧w",), "Close the active window", "close_window"),
    Command("new tab", "Tab management", (), "Create a new tab", "new_tab"),
    Command("copy to clipboard", "Copy/paste", (), "Copy the selection", "copy_to_clipboard"),
)


class Launch(FloatHost[ActionRunningBoss]):
    """A kitty with the pane as the Target window, an installed binary, a runtime dir and a usage store, all
    temporary, and a clock standing at NOW. `GO_TO_WORKSPACE` run against a window opens the Workspace picker over
    it, as kitty runs the no-UI kitten inside `combine`."""

    def __init__(self, case: unittest.TestCase) -> None:
        kitty = Kitty()
        super().__init__(case, kitty, ActionRunningBoss(kitty.boss.window_id_map))
        self.boss.kittens[GO_TO_WORKSPACE] = self._go_to_workspace
        self.usage = usage_store(self.runtime_dir / "cache", "commands")
        self.world = World(
            self.binary, str(self.runtime_dir), self.kitty.internals, self.usage, lambda: NOW, nullcontext
        )
        self.workspaces = FakeWorkspaces({PANE_ID: snapshot("alpha", "beta", active="alpha")})
        """The Workspaces of the Target window's OS window: alpha and beta open, alpha active."""
        self.workspace_pickers = 0
        """How many Workspace picker sources were made: one per open that builds its rows."""

    def open(
        self, world: World | None = None, target_window_id: int = PANE_ID, palette: tuple[Command, ...] = COMMANDS
    ) -> None:
        """The Command palette over the Commands `palette`, as its key map opens it."""

        def make(opening: Opening) -> Commands:
            return Commands(palette, opening.ranks)

        registered = dataclasses.replace(SOURCES["commands"], make=make)
        open_picker(self.boss, target_window_id, "commands", registered, world or self.world)

    def open_source(self, name: str, make: Callable[[Opening], PickerSource], target_window_id: int = PANE_ID) -> Path:
        """The Picker `name` over the source `make` makes, as its key opens it; its usage store."""
        usage = usage_store(self.runtime_dir / "cache", usage_name(name))
        registered = dataclasses.replace(SOURCES[name], make=make)
        open_picker(self.boss, target_window_id, name, registered, dataclasses.replace(self.world, usage_path=usage))
        return usage

    def open_workspaces(self, target_window_id: int = PANE_ID) -> None:
        """The Workspace picker over `workspaces`, with the recipe gamma, as its key opens it."""
        self.open_source("workspaces", self._workspace_picker, target_window_id)

    def _go_to_workspace(self, window: KittyWindow) -> None:
        self.open_workspaces(window.id)

    def _workspace_picker(self, opening: Opening) -> WorkspacePicker:
        self.workspace_pickers += 1
        return WorkspacePicker(self.workspaces, opening.target_window_id, ("gamma",), opening.ranks)

    def row_file(self) -> str:
        """The open Picker's row file."""
        ((*_, row_file),) = self.kitty.launched[-1:]
        return Path(row_file).read_text(encoding="utf-8")


class OpenTest(unittest.TestCase):
    def setUp(self) -> None:
        self.launch = Launch(self)
        self.launch.open()

    def test_runs_the_binary_on_a_row_file_of_the_commands(self) -> None:
        ((*_, binary, row_file),) = self.launch.kitty.launched
        self.assertEqual(binary, str(self.launch.binary))
        self.assertEqual(self.launch.row_files(), [Path(row_file)])
        expected = RowFile("Command palette", Commands(COMMANDS, {}).rows(), "Run a command…")
        self.assertEqual(self.launch.row_file(), encode(expected))

    def test_the_overlay_gets_the_pickers_look_right_before_the_binary(self) -> None:
        ((*options, _binary, _row_file),) = self.launch.kitty.launched
        self.assertEqual(options[-len(LAUNCH_COLOURS) :], list(LAUNCH_COLOURS))

    def test_only_this_user_can_read_the_row_file(self) -> None:
        (row_file,) = self.launch.row_files()
        self.assertEqual(stat.S_IMODE(os.stat(row_file).st_mode), 0o600)

    def test_shows_the_box_at_the_top_centre_at_once(self) -> None:
        overlay = self.launch.overlay()
        self.assertTrue(overlay.rendered)
        self.assertEqual(overlay.screen, box_at_top_centre(60, 5 + len(COMMANDS)))

    def test_a_small_tab_area_clamps_the_box_and_still_opens(self) -> None:
        launch = Launch(self)
        launch.kitty.cell = CellSize(20, 60)  # the 800x600 area is 40x10 cells, as small as the Drawer
        launch.open()
        overlay = launch.overlay()
        self.assertTrue(overlay.rendered)
        self.assertEqual((overlay.screen.xnum, overlay.screen.ynum), (38, 8), "60 columns shrunk inside the margin")

    def test_kitty_starts_the_binary_without_forking_and_shows_the_box_before_the_binary_may_draw(self) -> None:
        launch = Launch(self)
        at_exit: list[tuple[int, bool, object]] = []

        @contextmanager
        def no_fork() -> Generator[None]:
            """The binary waits for the exit (spawn.READY_FD) before it reads its size and draws."""
            launched = len(launch.kitty.launched)
            yield
            overlay = launch.overlay()
            at_exit.append((len(launch.kitty.launched) - launched, overlay.rendered, overlay.screen))

        launch.open(dataclasses.replace(launch.world, no_fork=no_fork))
        self.assertEqual(at_exit, [(1, True, box_at_top_centre(60, 5 + len(COMMANDS)))])


class ReplyTest(unittest.TestCase):
    def setUp(self) -> None:
        self.launch = Launch(self)
        self.launch.open()

    def test_a_run_reply_hands_the_target_window_back_then_runs_the_command_against_it_in_the_same_call(self) -> None:
        overlay = self.launch.overlay()
        kitty, boss = self.launch.kitty, self.launch.boss
        seen = as_it_runs(kitty, boss, "close_window")

        overlay.set_user_var(REPLY_VAR, run_reply(0))

        self.assertEqual(boss.ran, [("close_window", kitty.pane)])
        # A key typed next goes to kitty's active window, the top of the Target window's group.
        self.assertEqual(seen, [AsItRan(PANE_ID, True, False, True, True)], "the Picker was not handed back as it ran")
        self.assertEqual(boss.closing, [overlay])
        kitty.close(overlay)
        kitty.tick()
        self.assertEqual((boss.ran, boss.active_window_id, boss.errors), ([("close_window", kitty.pane)], PANE_ID, []))

    def test_only_the_first_reply_counts(self) -> None:
        overlay = self.launch.overlay()
        overlay.set_user_var(REPLY_VAR, run_reply(1))
        self.launch.reply(run_reply(2))
        self.assertEqual(self.launch.boss.ran, [("new_tab", self.launch.kitty.pane)])

    def test_other_user_vars_are_not_replies(self) -> None:
        self.launch.overlay().set_user_var("something_else", run_reply(1))
        self.assertEqual(self.launch.boss.closing, [])

    def test_closing_with_no_reply_runs_nothing(self) -> None:
        self.launch.kitty.close(self.launch.overlay())
        self.launch.kitty.tick()
        self.assertEqual((self.launch.boss.ran, self.launch.boss.errors), ([], []))

    def test_the_row_file_is_deleted_when_the_overlay_closes(self) -> None:
        self.launch.kitty.close(self.launch.overlay())
        self.assertEqual(self.launch.row_files(), [])

    def test_a_reply_of_another_version_shows_both_versions_and_runs_nothing(self) -> None:
        self.launch.reply(f'{{"version":{VERSION - 1},"run":0}}')
        self.assertEqual(
            self.launch.boss.errors,
            [
                (
                    "Command palette failed",
                    f"protocol version mismatch: kitty-picker v{VERSION - 1}, launcher v{VERSION}",
                )
            ],
        )
        self.assertEqual(self.launch.boss.handling, [None], "shown while an exception was handled: a traceback prompt")
        self.assertEqual(self.launch.boss.ran, [])

    def test_an_error_reply_shows_its_message(self) -> None:
        message = f"protocol version mismatch: row file v{VERSION}, kitty-picker v{VERSION - 1}"
        self.launch.reply(f'{{"version":{VERSION},"error":"{message}"}}')
        self.assertEqual(self.launch.boss.errors, [("Command palette failed", message)])

    def test_a_row_out_of_range_shows_an_error(self) -> None:
        self.launch.reply(run_reply(3))
        ((_, message),) = self.launch.boss.errors
        self.assertIn("row 3", message)
        self.assertEqual(self.launch.boss.ran, [])

    def test_a_vanished_target_window_shows_an_error_at_once(self) -> None:
        overlay = self.launch.overlay()
        del self.launch.boss.window_id_map[PANE_ID]  # kitty does not close an overlay with the window under it
        overlay.set_user_var(REPLY_VAR, run_reply(0))
        ((_, message),) = self.launch.boss.errors
        self.assertIn(f"Target window (id {PANE_ID}) closed", message)
        self.assertEqual(self.launch.boss.ran, [])
        self.assertEqual(self.launch.boss.closing, [overlay])


class FailureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.launch = Launch(self)

    def assertNothingOpened(self) -> None:
        self.assertEqual(self.launch.kitty.launched, [])
        self.assertEqual(self.launch.row_files(), [])

    def test_a_missing_binary_shows_the_install_command(self) -> None:
        self.launch.binary.unlink()
        self.launch.open()
        ((title, message),) = self.launch.boss.errors
        self.assertEqual(title, "Command palette failed")
        self.assertIn(INSTALL, message)
        self.assertNothingOpened()

    def test_an_unset_runtime_dir_shows_the_cause(self) -> None:
        self.launch.open(dataclasses.replace(self.launch.world, runtime_dir=None))
        ((_, message),) = self.launch.boss.errors
        self.assertIn("XDG_RUNTIME_DIR is not set", message)
        self.assertNothingOpened()

    def test_an_unwritable_row_file_shows_the_cause(self) -> None:
        missing = self.launch.runtime_dir / "missing"
        self.launch.open(dataclasses.replace(self.launch.world, runtime_dir=str(missing)))
        ((_, message),) = self.launch.boss.errors
        self.assertIn("No such file or directory", message)
        self.assertIn(str(missing), message)
        self.assertNothingOpened()

    def test_a_failed_launch_deletes_the_row_file(self) -> None:
        def fail(_boss: object, _args: Sequence[str], _tab: object) -> None:
            raise RuntimeError("launch failed")

        internals = dataclasses.replace(self.launch.kitty.internals, launch=fail)
        with self.assertRaisesRegex(RuntimeError, "launch failed"):
            self.launch.open(dataclasses.replace(self.launch.world, internals=internals))
        self.assertEqual(self.launch.row_files(), [])

    def test_a_tab_floating_another_float_hands_it_back_and_the_palette_opens_over_its_window_at_once(self) -> None:
        other = self.launch.kitty.open_overlay()
        self.launch.open()
        self.assertEqual(self.launch.boss.closing, [other])
        self.assertEqual(self.launch.boss.reorders, [(PANE_ID, False, False)])
        self.assertEqual(self.launch.kitty.launched[-1][:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
        self.assertIn("Command palette", self.launch.row_file())
        self.assertEqual(self.launch.boss.errors, [])


class UsageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.launch = Launch(self)

    def run_row(self, row: int) -> None:
        self.launch.open()
        self.launch.reply(run_reply(row))

    def test_a_run_is_recorded_and_the_next_open_lists_it_first_with_its_rank(self) -> None:
        self.run_row(2)
        self.assertEqual(load(self.launch.usage), {"copy_to_clipboard": Use(1, NOW)})
        self.launch.open()
        rows = Commands(COMMANDS, {"copy_to_clipboard": 1}).rows()
        self.assertEqual((rows[0].title, rows[0].frecency), ("copy to clipboard", 1))
        self.assertEqual(self.launch.row_file(), encode(RowFile("Command palette", rows, "Run a command…")))

    def test_a_corrupt_store_opens_with_no_usage_and_the_run_writes_it_anew(self) -> None:
        self.launch.usage.parent.mkdir(parents=True)
        self.launch.usage.write_text("{not json", encoding="utf-8")
        self.run_row(0)
        self.assertEqual(self.launch.boss.errors, [])
        self.assertEqual(load(self.launch.usage), {"close_window": Use(1, NOW)})

    def test_a_run_that_cannot_be_recorded_still_runs_and_says_why(self) -> None:
        unwritable = self.launch.binary / "commands.json"  # its directory is a file
        self.launch.world = dataclasses.replace(self.launch.world, usage_path=unwritable)
        self.run_row(0)
        self.assertEqual(self.launch.boss.ran, [("close_window", self.launch.kitty.pane)])
        ((_, message),) = self.launch.boss.errors
        self.assertIn(f"`close_window` ran, but its use cannot be recorded in {unwritable}", message)


class TraceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.launch = Launch(self)
        self.log = self.launch.runtime_dir / TRACE_LOG

    def test_with_the_trace_off_the_row_file_has_no_stamps_and_the_binary_is_not_traced(self) -> None:
        self.launch.open()
        ((*_, colour, binary, _row_file),) = self.launch.kitty.launched
        self.assertEqual((colour, binary), (LAUNCH_COLOURS[-1], str(self.launch.binary)))
        self.assertNotIn('"trace"', self.launch.row_file())

    def test_with_the_trace_on_the_row_file_and_the_binarys_argv_carry_the_stamps(self) -> None:
        stamps = iter((2_000_000, 3_000_000))
        trace = Tracing(1_000_000, lambda: next(stamps), self.log)
        self.launch.open(dataclasses.replace(self.launch.world, trace=trace))
        ((*_, binary, flag, _row_file),) = self.launch.kitty.launched
        self.assertEqual((binary, flag), (str(self.launch.binary), "--trace=3000000"))
        rows = Commands(COMMANDS, {}).rows()
        expected = RowFile("Command palette", rows, "Run a command…", trace=Trace(1_000_000, 2_000_000, str(self.log)))
        self.assertEqual(self.launch.row_file(), encode(expected))


class ToggleTest(unittest.TestCase):
    def test_the_palettes_key_pressed_in_the_palette_closes_it_and_runs_nothing(self) -> None:
        launch = Launch(self)
        launch.open()
        overlay = launch.overlay()
        launch.open(target_window_id=overlay.id)  # the key map runs the kitten over the focused palette
        self.assertEqual(launch.boss.closing, [overlay])
        self.assertEqual(launch.boss.reorders, [(PANE_ID, False, False)], "the Target window handed back in the call")
        self.assertEqual(launch.boss.active_window_id, PANE_ID)
        self.assertNotIn(FLOAT_MARK, vars(launch.kitty.tab))
        self.assertEqual(len(launch.kitty.launched), 1, "no second palette")
        launch.kitty.close(overlay)
        launch.kitty.tick()
        self.assertEqual((launch.row_files(), launch.boss.ran, launch.boss.errors), ([], [], []))
        self.assertEqual(len(launch.kitty.launched), 1, "nor once it has closed")


class WorkspacePickerToggleTest(unittest.TestCase):
    """`ctrl+space g o` in the Workspace picker: the picker gives way to the Leader chord, which takes its Target
    window, and `g o` there opens nothing, so the Workspace picker's chord toggles it."""

    def setUp(self) -> None:
        self.launch = Launch(self)
        self.launch.open_workspaces()
        self.picker = self.launch.overlay()
        self.target = self.launch.press_leader(self.picker.id)  # ctrl+space in the Workspace picker

    def test_the_picker_closes_and_the_chord_takes_its_target_window(self) -> None:
        self.assertEqual(self.launch.boss.closing, [self.picker])
        self.assertEqual(self.target, LeaderChordTarget(PANE_ID, "picker workspaces"))
        self.assertEqual(self.launch.row_files(), [], "the picker's row file went with it")

    def test_g_o_there_opens_nothing(self) -> None:
        self.launch.run_chord(self.target, GO_TO_WORKSPACE)
        self.assertEqual(len(self.launch.kitty.launched), 1, "the picker, then no picker")
        self.assertEqual(self.launch.workspace_pickers, 1, "nothing built for the open that closes it")
        self.assertEqual(self.launch.boss.ran, [(GO_TO_WORKSPACE, self.launch.kitty.pane)])
        self.assertEqual(self.launch.row_files(), [])
        self.assertNotIn(FLOAT_MARK, vars(self.launch.kitty.tab))
        self.assertNotIn(GAVE_WAY_MARK, vars(self.launch.kitty.pane))
        self.assertEqual(self.launch.boss.errors, [])

    def test_another_chord_there_runs_against_the_target_window(self) -> None:
        self.launch.run_chord(self.target, "close_window")
        self.assertEqual(self.launch.boss.ran, [("close_window", self.launch.kitty.pane)])


class SwitchTest(unittest.TestCase):
    """Another Picker's key in the Command palette: its kitty shortcut (the key map runs the kitten over the focused
    palette), which hands the palette's Target window back and opens that Picker over it in the key's call; or
    `ctrl+space g o`, where the palette gives way to the Leader chord, which takes its Target window, and `g o` there
    opens the Workspace picker over that window."""

    def setUp(self) -> None:
        self.launch = Launch(self)
        self.launch.open()
        self.palette = self.launch.overlay()

    def switch(self) -> None:
        """ctrl+space in the palette, which kitty closes; `g o` in the chord."""
        target = self.launch.press_leader(self.palette.id)
        self.launch.run_chord(target, GO_TO_WORKSPACE)

    def assertWorkspacePickerOverTheTargetWindow(self) -> None:
        self.assertEqual(self.launch.kitty.launched[-1][:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
        rows = WorkspacePicker(self.launch.workspaces, PANE_ID, ("gamma",), {}).rows()
        self.assertEqual([row.title for row in rows], ["alpha", "beta", "gamma"])
        self.assertEqual(self.launch.row_file(), encode(RowFile("Workspace picker", rows, "Go to a Workspace…")))
        self.assertEqual(self.launch.boss.errors, [])

    def test_its_shortcut_in_the_palette_opens_the_workspace_picker_over_the_palettes_target_window_at_once(
        self,
    ) -> None:
        self.launch.open_workspaces(target_window_id=self.palette.id)

        self.assertEqual(self.launch.boss.closing, [self.palette])
        self.assertEqual(self.launch.boss.reorders, [(PANE_ID, False, False)], "the palette handed its window back")
        picker = self.launch.overlay()
        self.assertEqual(self.launch.kitty.tab.group, [self.palette, self.launch.kitty.pane, picker])
        self.assertEqual(self.launch.boss.active_window_id, picker.id)
        self.assertWorkspacePickerOverTheTargetWindow()

    def test_after_its_shortcut_the_leader_key_and_g_o_in_the_workspace_picker_open_nothing(self) -> None:
        self.launch.open_workspaces(target_window_id=self.palette.id)
        picker = self.launch.overlay()
        self.launch.kitty.close(self.palette)

        target = self.launch.press_leader(picker.id)
        self.launch.run_chord(target, GO_TO_WORKSPACE)

        self.assertEqual(target, LeaderChordTarget(PANE_ID, "picker workspaces"))
        self.assertEqual(len(self.launch.kitty.launched), 2, "the palette, the picker, then no picker")
        self.assertEqual(self.launch.workspace_pickers, 1, "nothing built for the open that closes it")
        self.assertNotIn(FLOAT_MARK, vars(self.launch.kitty.tab))
        self.assertEqual(self.launch.boss.errors, [])

    def test_then_g_o_opens_the_workspace_picker_over_the_palettes_target_window(self) -> None:
        self.switch()
        self.assertEqual(self.launch.boss.closing, [self.palette])
        self.assertWorkspacePickerOverTheTargetWindow()

    def test_its_run_switches_workspace_and_is_recorded_under_the_name(self) -> None:
        self.switch()
        self.launch.reply(run_reply(2))
        self.assertEqual(self.launch.workspaces.calls, [("switch_to", "gamma")])
        usage = usage_store(self.launch.runtime_dir / "cache", "workspaces")
        self.assertEqual(load(usage), {"gamma": Use(1, NOW)})
        self.assertEqual(self.launch.boss.errors, [])

    def test_the_palettes_key_in_it_switches_back_at_once_its_row_file_written_in_the_keys_call(self) -> None:
        self.switch()
        picker = self.launch.overlay()
        reorders = len(self.launch.boss.reorders)

        self.launch.open(target_window_id=picker.id)  # ctrl+shift+; in the Workspace picker

        self.assertEqual(self.launch.boss.closing[-1], picker)
        self.assertEqual(self.launch.boss.reorders[reorders:], [(PANE_ID, False, False)])
        palette = self.launch.overlay()
        self.assertEqual(self.launch.kitty.tab.group, [picker, self.launch.kitty.pane, palette])
        self.assertEqual(self.launch.kitty.launched[-1][:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
        self.assertIn("Command palette", self.launch.row_file())
        self.assertEqual(self.launch.boss.errors, [])

    def test_a_go_to_workspace_row_in_the_palette_that_replaced_the_picker_opens_it(self) -> None:
        """Only its Leader chord toggles the Workspace picker: a palette row is not its key."""
        self.switch()
        picker = self.launch.overlay()
        go_to = Command("go to workspace", "Workspaces", ("␣go",), "Go to a Workspace", GO_TO_WORKSPACE)
        self.launch.open(target_window_id=picker.id, palette=(go_to,))  # ctrl+shift+; in the Workspace picker
        self.launch.kitty.close(picker)
        self.launch.reply(run_reply(0))
        self.assertIn("Workspace picker", self.launch.row_file())
        self.assertEqual(self.launch.boss.errors, [])

    def test_a_target_window_closed_before_the_switch_shows_an_error_and_opens_nothing(self) -> None:
        self.switch()
        picker = self.launch.overlay()
        launched, row_files = len(self.launch.kitty.launched), self.launch.row_files()
        del self.launch.boss.window_id_map[PANE_ID]

        self.launch.open(target_window_id=picker.id)  # ctrl+shift+; in the Workspace picker

        ((title, _),) = self.launch.boss.errors
        self.assertEqual(title, "Command palette failed")
        self.assertEqual(len(self.launch.kitty.launched), launched)
        self.assertEqual(self.launch.row_files(), row_files, "no palette row file")
        self.assertEqual(self.launch.boss.closing[-1], picker)
        self.assertNotIn(FLOAT_MARK, vars(self.launch.kitty.tab))


class WindowPickerTest(unittest.TestCase):
    """The Window picker through the launcher over the pane, beside the other pane and a window that closes while the
    Picker is open."""

    GONE = 7

    def setUp(self) -> None:
        self.launch = Launch(self)
        self.focusing = WindowsBoss(self.launch.boss.window_id_map)
        """kitty's Boss as the Window picker finds and focuses windows through it."""
        windows = (
            FakeKittyWindow(PANE_ID, "alpha", 2.0),
            FakeKittyWindow(OTHER_PANE_ID, "alpha", 1.0),
            FakeKittyWindow(self.GONE, "alpha", 3.0),
        )
        self.tab = kitty_tab(*windows, title="t", active=PANE_ID)
        self.usage = self.launch.open_source("windows", self.window_picker)

    def window_picker(self, opening: Opening) -> WindowPicker:
        tabs = [FakeTabManager([self.tab], self.tab)]
        return WindowPicker(self.focusing, FakeWorkspaces({}), tabs, opening.target_window_id, HOME)

    def test_opens_a_row_file_of_the_windows_titled_window_picker(self) -> None:
        rows = self.window_picker(Opening(self.launch.boss, PANE_ID, {})).rows()
        self.assertEqual(self.launch.row_file(), encode(RowFile("Window picker", rows, "Go to a window…")))

    def test_a_window_closed_while_it_was_open_is_gone_in_kittys_error_window_and_nothing_is_focused(self) -> None:
        self.launch.reply(run_reply(0))
        self.assertEqual(self.launch.boss.errors, [("Window picker failed", f"window {self.GONE} is gone")])
        self.assertEqual(self.focusing.log, [])
        self.assertFalse(self.usage.exists(), "nothing recorded")

    def test_a_window_still_open_is_focused(self) -> None:
        self.launch.reply(run_reply(1))
        self.assertEqual(self.focusing.log, [("focus", OTHER_PANE_ID, True)])
        self.assertEqual(self.launch.boss.errors, [])


class TabPickerTest(unittest.TestCase):
    """The Tab picker through the launcher over the pane's tab, beside the other pane's tab and a tab that closes while
    the Picker is open."""

    PANE_TAB, OTHER_TAB, GONE_TAB = 1, 2, 3

    def setUp(self) -> None:
        self.launch = Launch(self)
        self.gone = kitty_tab(FakeKittyWindow(7, "alpha", 3.0), title="gone", active=7, tab_id=self.GONE_TAB)
        tabs = [
            kitty_tab(FakeKittyWindow(PANE_ID, "alpha", 2.0), title="pane", active=PANE_ID, tab_id=self.PANE_TAB),
            kitty_tab(
                FakeKittyWindow(OTHER_PANE_ID, "alpha", 1.0), title="other", active=OTHER_PANE_ID, tab_id=self.OTHER_TAB
            ),
            self.gone,
        ]
        self.manager = FakeTabManager(tabs, tabs[0])
        self.focusing = TabsBoss(self.launch.boss.window_id_map, tab_managers=[self.manager])
        """kitty's Boss as the Tab picker finds tabs and focuses windows through it."""
        self.usage = self.launch.open_source("tabs", self.tab_picker)

    def tab_picker(self, opening: Opening) -> TabPicker:
        return TabPicker(self.focusing, FakeWorkspaces({}), [self.manager], opening.target_window_id)

    def test_opens_a_row_file_of_the_tabs_titled_tab_picker(self) -> None:
        rows = self.tab_picker(Opening(self.launch.boss, PANE_ID, {})).rows()
        self.assertEqual([row.title for row in rows], ["gone", "other", "pane"])
        self.assertEqual(self.launch.row_file(), encode(RowFile("Tab picker", rows, "Go to a tab…")))

    def test_a_tab_closed_while_it_was_open_is_gone_in_kittys_error_window_and_nothing_is_focused(self) -> None:
        self.manager.tabs.remove(self.gone)
        self.launch.reply(run_reply(0))
        self.assertEqual(self.launch.boss.errors, [("Tab picker failed", f"tab {self.GONE_TAB} is gone")])
        self.assertEqual(self.focusing.log, [])
        self.assertFalse(self.usage.exists(), "nothing recorded")

    def test_a_tab_still_open_has_its_window_focused(self) -> None:
        self.launch.reply(run_reply(1))
        self.assertEqual(self.focusing.log, [("focus", OTHER_PANE_ID, True)])
        self.assertEqual(self.launch.boss.errors, [])


class _SessionPickerCase(unittest.TestCase):
    """The Session picker through the launcher over the pane's OS window (rows: zsh, the ksession Session saved, the
    project folder tool), its Session and folder on disk."""

    def setUp(self) -> None:
        self.launch = Launch(self)
        home = self.launch.runtime_dir / "home"
        (home / "sessions").mkdir(parents=True)
        (home / "sessions" / "saved.conf").write_text("new_tab\n", encoding="utf-8")
        (home / "projects" / "tool").mkdir(parents=True)
        self.places = places_under(home, (home / "projects",))
        tab = kitty_tab(FakeKittyWindow(PANE_ID, "", 1.0, "zsh"), title="zsh", active=PANE_ID)
        self.kitty = SessionsBoss(self.launch.boss.window_id_map, tab_managers=[FakeTabManager([tab], tab, 1)])
        """kitty's Boss as the Session picker lists, focuses, launches and deletes through it."""
        self.usage = self.launch.open_source("sessions", self.session_picker)

    def session_picker(self, opening: Opening) -> SessionPicker:
        return SessionPicker(self.kitty, opening.target_window_id, self.places, opening.ranks)


class SessionPickerTest(_SessionPickerCase):
    def test_a_run_is_recorded_under_its_key_and_the_next_open_lists_it_first(self) -> None:
        self.launch.reply(run_reply(2))
        tool = self.places.home / "projects" / "tool"
        launch = ("launch", "--type=os-window", "--os-window-class=kitty-project-tool", f"--cwd={tool}")
        self.assertEqual(self.kitty.log, [("remote", *launch)])
        self.assertEqual(load(self.usage), {"tool": Use(1, NOW)})
        self.launch.open_source("sessions", self.session_picker)
        rows = self.session_picker(Opening(self.launch.boss, PANE_ID, {"tool": 1})).rows()
        self.assertEqual([row.title for row in rows], ["tool", "zsh", "saved"])
        expected = RowFile(SESSIONS_TITLE, rows, SESSIONS_PLACEHOLDER, deletes=True)
        self.assertEqual(self.launch.row_file(), encode(expected))
        self.assertEqual(self.launch.boss.errors, [])

    def test_a_missing_ksession_binary_shows_in_kittys_error_window_and_nothing_is_recorded(self) -> None:
        self.launch.reply(run_reply(1))
        ((title, message),) = self.launch.boss.errors
        self.assertEqual(title, "Session picker failed")
        self.assertIn(f"the ksession binary {self.places.ksession} is missing", message)
        self.assertFalse(self.usage.exists(), "nothing recorded")


class DeleteTest(_SessionPickerCase):
    """`ctrl+d` twice in the Session picker."""

    SAVED, TOOL = 1, 2

    def setUp(self) -> None:
        super().setUp()
        self.overlay = self.launch.overlay()
        self.rm_saved = ("background", str(self.places.ksession), "rm", "saved")
        """How the fake kitty logs deleting the Session saved."""

    def install_ksession(self) -> None:
        self.places.ksession.write_text("#!/bin/sh\n")
        self.places.ksession.chmod(stat.S_IRWXU)

    def delete(self, row: int) -> None:
        """The binary sends a delete reply and stays open; kitty then runs what was left for later."""
        self.overlay.set_user_var(REPLY_VAR, delete_reply(row))
        self.launch.kitty.tick()

    def test_a_delete_reply_deletes_the_row_on_a_later_tick_and_leaves_the_picker_open(self) -> None:
        self.install_ksession()
        self.overlay.set_user_var(REPLY_VAR, delete_reply(self.SAVED))
        self.assertEqual(self.kitty.log, [], "not while kitty parses the reply")
        self.launch.kitty.tick()
        self.assertEqual(self.kitty.log, [self.rm_saved])
        self.assertEqual((self.launch.boss.closing, self.launch.boss.errors), ([], []))
        self.assertNotEqual(self.launch.row_files(), [], "the row file stays while the Picker is open")

    def test_deletes_then_a_run_runs_that_row(self) -> None:
        self.install_ksession()
        self.delete(self.SAVED)
        self.launch.reply(run_reply(self.TOOL))
        tool = self.places.home / "projects" / "tool"
        launch = ("launch", "--type=os-window", "--os-window-class=kitty-project-tool", f"--cwd={tool}")
        self.assertEqual(self.kitty.log, [self.rm_saved, ("remote", *launch)])
        self.assertEqual(self.launch.boss.closing, [self.overlay])
        self.assertEqual(self.launch.boss.errors, [])

    def test_the_deleted_rows_use_is_forgotten_and_the_rest_kept(self) -> None:
        self.install_ksession()
        save(self.usage, {"saved": Use(2, NOW), "tool": Use(1, NOW)})
        self.delete(self.SAVED)
        self.assertEqual(load(self.usage), {"tool": Use(1, NOW)})

    def test_a_delete_that_fails_shows_why_in_kittys_error_window_and_the_picker_stays_open(self) -> None:
        save(self.usage, {"saved": Use(2, NOW)})
        self.delete(self.SAVED)
        ((title, message),) = self.launch.boss.errors
        self.assertEqual(title, "Session picker failed")
        self.assertIn(f"the ksession binary {self.places.ksession} is missing", message)
        self.assertEqual((self.kitty.log, self.launch.boss.closing), ([], []))
        self.assertEqual(load(self.usage), {"saved": Use(2, NOW)}, "its use is kept")

    def test_a_delete_out_of_range_closes_the_picker_and_says_so(self) -> None:
        self.install_ksession()
        self.launch.reply(delete_reply(3))
        self.assertEqual(self.launch.boss.closing, [self.overlay])
        ((_, message),) = self.launch.boss.errors
        self.assertIn("row 3", message)
        self.assertEqual(self.kitty.log, [])


class PaletteDeleteTest(unittest.TestCase):
    """The Command palette, whose source deletes no rows."""

    def setUp(self) -> None:
        self.launch = Launch(self)
        self.launch.open()

    def test_its_row_file_says_it_deletes_nothing(self) -> None:
        self.assertIn('"deletes":false', self.launch.row_file())

    def test_a_delete_reply_fails_and_closes_it(self) -> None:
        overlay = self.launch.overlay()
        self.launch.reply(delete_reply(0))
        message = "kitty-picker asked to delete row 0, but this Picker deletes no rows"
        self.assertEqual(self.launch.boss.errors, [("Command palette failed", message)])
        self.assertEqual(self.launch.boss.closing, [overlay])
        self.assertEqual(self.launch.boss.ran, [])


class LoadSessionTest(unittest.TestCase):
    """The Session picker's load mode through the launcher, over the pane, the one window of its OS window's one tab,
    beside the ksession Session `saved` of two tabs on disk."""

    def setUp(self) -> None:
        self.launch = Launch(self)
        home = self.launch.runtime_dir / "home"
        (home / "sessions").mkdir(parents=True)
        self.saved = home / "sessions" / "saved.conf"
        self.saved.write_text("new_tab edit\nnew_tab run\n", encoding="utf-8")
        self.places = places_under(home)
        tab = kitty_tab(FakeKittyWindow(PANE_ID, "", 1.0, "zsh"), title="zsh", active=PANE_ID, tab_id=1)
        self.tabs = FakeLoadingTabs([tab], tab, os_window_id=1)
        self.kitty = LoadingBoss(self.launch.boss.window_id_map, tab_managers=[self.tabs])
        """kitty's Boss as load mode lists and loads through it."""
        self.usage = self.launch.open_source("load-session", self.loader)

    def loader(self, opening: Opening) -> SessionPicker:
        load = fake_loader(self.kitty, self.tabs, self.launch.kitty.ticks.later).load
        return SessionPicker(self.kitty, opening.target_window_id, self.places, opening.ranks, load)

    def test_the_title_names_the_mode_rows_delete_as_in_s_and_a_load_adds_the_tabs_and_is_recorded_with_s(self) -> None:
        rows = self.loader(Opening(self.launch.boss, PANE_ID, {})).rows()
        self.assertEqual(self.launch.row_file(), encode(RowFile(LOAD_TITLE, rows, LOAD_PLACEHOLDER, deletes=True)))
        self.launch.reply(run_reply(1))
        self.assertEqual([tab.title for tab in self.tabs], ["zsh", "edit", "run"])
        self.assertEqual(self.usage, usage_store(self.launch.runtime_dir / "cache", "sessions"), "where `s` ranks it")
        self.assertEqual(load(self.usage), {"saved": Use(1, NOW)})
        self.assertEqual(self.launch.boss.errors, [])

    def test_a_session_that_fails_to_load_shows_in_kittys_error_window_and_nothing_is_recorded(self) -> None:
        self.saved.write_text("bogus\n", encoding="utf-8")
        self.launch.reply(run_reply(1))
        message = "cannot load ~/sessions/saved.conf: Unknown command in session file: bogus"
        self.assertEqual(self.launch.boss.errors, [("Load session failed", message)])
        self.assertEqual([tab.title for tab in self.tabs], ["zsh"])
        self.assertFalse(self.usage.exists(), "nothing recorded")


class GoToTest(unittest.TestCase):
    """The Command palette's "go to" Commands, as the Chord spec defines them: each opens its Picker over the palette's
    Target window, as kitty runs the no-UI kitten inside `combine`."""

    def test_each_go_to_row_opens_its_picker_over_the_target_window(self) -> None:
        go_tos = tuple(
            Command(leaf.desc, leaf.section, (), "", leaf.action)
            for leaf in load_chord_spec(CHORD_SPEC)
            if leaf.desc.startswith("go to")
        )
        self.assertEqual(len(go_tos), 4)
        for row, go_to in enumerate(go_tos):
            with self.subTest(go_to.title):
                launch = Launch(self)
                name = go_to.action.rsplit(" ", 1)[-1]
                launch.boss.kittens[go_to.action] = partial(self._open_empty, launch, name)
                launch.open(palette=go_tos)
                launch.reply(run_reply(row))
                registered = SOURCES[name]
                self.assertEqual(launch.kitty.launched[-1][:2], ["--type=overlay", f"--next-to=id:{PANE_ID}"])
                self.assertEqual(launch.row_file(), encode(RowFile(registered.title, (), registered.placeholder)))
                self.assertEqual(launch.boss.errors, [])

    @staticmethod
    def _open_empty(launch: Launch, name: str, window: KittyWindow) -> None:
        """Picker `name` over window `window`, with no rows."""
        launch.open_source(name, lambda opening: Commands((), opening.ranks), window.id)


class PaletteSizeTest(unittest.TestCase):
    def test_sixty_percent_of_the_columns_between_60_and_100(self) -> None:
        cases = {50: 60, 100: 60, 120: 72, 150: 90, 200: 100}
        for columns, expected in cases.items():
            with self.subTest(columns=columns):
                self.assertEqual(palette_size(BoxSize(columns, 40), 5).columns, expected)

    def test_the_chrome_then_between_1_and_12_rows(self) -> None:
        self.assertEqual(palette_size(BoxSize(100, 40), 0).lines, 6, "a line for No matches")
        self.assertEqual(palette_size(BoxSize(100, 40), 5).lines, 10)
        self.assertEqual(palette_size(BoxSize(100, 40), 200).lines, 17)


class LeaderChordTest(unittest.TestCase):
    def test_the_launchers_key_in_the_palette_closes_it_and_the_chord_takes_its_target_window(self) -> None:
        launch = Launch(self)
        launch.open()
        palette = launch.overlay()

        target = leader_chord_target(launch.boss, palette.id, "the Leader chord")

        self.assertEqual(target, LeaderChordTarget(PANE_ID, "picker commands"))
        self.assertEqual(launch.boss.closing, [palette])
        launch.kitty.close(palette)
        launch.kitty.tick()
        self.assertEqual(len(launch.kitty.launched), 1, "nothing opens in its place")
        self.assertEqual((launch.row_files(), launch.boss.ran, launch.boss.errors), ([], [], []))


if __name__ == "__main__":
    unittest.main()
