"""Live Workspace picker tests: the kitten, the launcher, the Workspaces port and the installed kitty-picker in a
private kitty set up for Workspaces (scripts/tests/workspaces/live_support.py).

The picker opens the way its Leader chord `ctrl+space g o` runs it (the kitten
through `action`), over the active window of the Workspace switched to last;
LivePickerSwitchTest types the Leader chord itself, through kitty's key
dispatch. The Sidebar runs as the user's
kitty.conf starts it, so a switch shows there through its own live refresh. The
picker closes on focus loss, so kitty's OS window gets compositor focus first.
Needs the binary installed (`cargo install --path crates/kitty_picker --root
~/.local`) and runs only with PICKER_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

from kitty_remote.live_testing import (
    KeyPress,
    poll,
    screen_text_lines,
    shows,
    skip_unless_live,
    type_text,
    wait_until,
)
from kitty_workspaces.sidebar_view import ACTIVE_MARKER
from live_support import ALPHA, BETA, GAMMA
from picker_live import MARKER, SWITCH_S, OpenWorkspacesCase, open_picker
from pickers.frecency import load
from pickers.launcher import usage_store
from which_key_live import FOCUSED, HELD, LEADER, UNDER_THE_WAIT, checkout_leader_map, warm_the_launcher


@skip_unless_live("PICKER_LIVE")
class LiveWorkspacePickerTest(OpenWorkspacesCase):
    autostart_sidebar = True

    def run_row(self, picker: int, name: str) -> None:
        """Type `name`, wait until its row is selected, and press Enter."""
        type_text(self.kitty.address, name)
        selected = poll(lambda: shows(self.kitty, picker, f"{MARKER} {name}"))
        self.assertIsNotNone(selected, self.kitty.screen_text(picker))
        self.kitty.press("enter", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")

    def sidebar_marks_active(self, name: str) -> bool | None:
        """Whether the Sidebar marks `name` as the active Workspace; None while there is no Sidebar to read."""
        sidebars = self.kitty.workspaces.sidebar_window_ids()
        if not sidebars:
            return None
        lines = screen_text_lines(self.kitty, sidebars[0])
        return True if lines and any(line.startswith(ACTIVE_MARKER) and name in line for line in lines) else None

    def test_lists_the_open_workspaces_then_the_recipe_and_opens_and_switches_through_it(self) -> None:
        picker = open_picker(self, self.kitty, "workspaces")

        def rows() -> list[str] | None:
            lines = screen_text_lines(self.kitty, picker) or []
            found = [line for line in lines if any(f" {name}" in line for name in (ALPHA, BETA, GAMMA))]
            return found if len(found) == 3 else None

        listed = poll(rows)
        assert listed is not None, self.kitty.screen_text(picker)
        self.assertEqual([next(n for n in (ALPHA, BETA, GAMMA) if n in line) for line in listed], [ALPHA, BETA, GAMMA])
        self.assertEqual(["recipe" in line for line in listed], [False, False, True])

        self.run_row(picker, GAMMA)
        self.assertActive(GAMMA)
        self.assertIsNotNone(poll(lambda: self.sidebar_marks_active(GAMMA), SWITCH_S), "the Sidebar missed gamma")

        self.run_row(open_picker(self, self.kitty, "workspaces"), ALPHA)
        self.assertActive(ALPHA)
        self.assertIsNotNone(poll(lambda: self.sidebar_marks_active(ALPHA), SWITCH_S), "the Sidebar missed alpha")

        usage = usage_store(self.kitty.config_dir / "cache", "workspaces")
        self.assertEqual(set(load(usage)), {GAMMA, ALPHA}, "both runs are recorded by Workspace name")
        self.assertLogClean(self.kitty)


@skip_unless_live("PICKER_LIVE")
class LivePickerSwitchTest(OpenWorkspacesCase):
    """The Workspace picker and the Leader chord giving way to each other: this checkout's ctrl+space map (the
    launcher), its Leader key handed to kitty's key dispatch in a turn of its own under the Which-key popup's wait, so
    kitty has removed the Picker before `g o`, as CommandPaletteGivesWayTest does. Each test warms the launcher first
    (warm_the_launcher): a warm press takes 1.2-1.4 ms of kitty's main thread idle and 2.3-5.2 ms under one busy loop
    per CPU, so the pause leaves kitty more than 80 ms to remove the Picker, where the launcher's first press can take
    all of it."""

    def more_conf(self) -> tuple[str, ...]:
        return (checkout_leader_map(self),)

    def test_ctrl_space_g_o_in_the_palette_switches_to_the_workspace_picker_over_the_same_window(self) -> None:
        target = self.kitty.active_window()
        warm_the_launcher(self.kitty)
        palette = open_picker(self, self.kitty, "commands")
        before = self.kitty.window_ids()

        handled = self.kitty.handle_keys(
            [HELD, FOCUSED, LEADER, UNDER_THE_WAIT, KeyPress.typing("g"), KeyPress.typing("o")]
        )  # in the palette

        self.assertNotIn(palette, handled.windows[1], "the palette had not given way to the Leader chord before g")
        self.assertTrue(wait_until(lambda: palette not in self.kitty.window_ids()), "the palette stayed open")
        picker = self.kitty.opened_since(before - {palette}, timeout_s=5)
        assert picker is not None, f"the Workspace picker never opened; kitty's log:\n{self.kitty.log.read_text()}"
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, picker, "Workspace picker")), self.kitty.screen_text(picker)
        )
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertEqual(self.kitty.active_window(), target, "focus is back on the Target window")
        self.assertLogClean(self.kitty)

    def test_ctrl_space_g_o_in_the_workspace_picker_closes_it_and_opens_nothing(self) -> None:
        target = self.kitty.active_window()
        warm_the_launcher(self.kitty)
        picker = open_picker(self, self.kitty, "workspaces")
        before = self.kitty.window_ids()

        handled = self.kitty.handle_keys(
            [HELD, FOCUSED, LEADER, UNDER_THE_WAIT, KeyPress.typing("g"), KeyPress.typing("o")]
        )  # in the picker

        self.assertNotIn(
            picker, handled.windows[1], "the Workspace picker had not given way to the Leader chord before g"
        )
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertIsNone(self.kitty.opened_since(before - {picker}, timeout_s=1.5), "a Workspace picker opened again")
        self.assertEqual(self.kitty.active_window(), target, "focus is back on the Target window")
        self.assertLogClean(self.kitty)
