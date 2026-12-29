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
LivePickerSwitchTest's private kitty runs with a home of its own
(picker_live.private_session_home) holding the installed `kitty-picker` and
this checkout's release build of the Which-key popup's binary (run.sh builds it
with PICKER_LIVE=1; skipped without it), so the user's install never matters.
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
from picker_live import MARKER, SWITCH_S, OpenWorkspacesCase, open_picker, private_session_home
from pickers.frecency import load
from pickers.launcher import BINARY, usage_store
from which_key_live import (
    FOCUSED,
    HELD,
    LEADER,
    POPUP_S,
    WHICH_KEY_BUILD,
    assert_a_and_b_typed,
    checkout_leader_map,
    keys_then_a_and_b,
    skip_unless_built,
    window_showing,
)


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
    launcher), its Leader key handed to kitty's key dispatch in a turn of its own, then `g o` once kitty has removed
    the Picker and the Which-key popup shows over the Target window (PickerGivesWayToThePopupTest), or the whole chord
    typed in one turn, before kitty removed the Picker."""

    def setUp(self) -> None:
        skip_unless_built(self, WHICH_KEY_BUILD)
        _ = private_session_home(self, (BINARY, WHICH_KEY_BUILD))
        super().setUp()

    def more_conf(self) -> tuple[str, ...]:
        return (checkout_leader_map(self),)

    def leader_in(self, picker: int) -> int:
        """The Leader key pressed in the Picker `picker`, kitty's active window: the Which-key popup's window, once
        kitty has removed the Picker and the popup shows over the Target window."""
        before = self.kitty.window_ids()

        self.assertEqual(self.kitty.dispatch_keys([HELD, FOCUSED, LEADER]), frozenset(), "a process started")

        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the Picker stayed open")
        return window_showing(self, self.kitty, before, "╭─ which-key ")

    def test_ctrl_space_g_o_in_the_palette_switches_to_the_workspace_picker_over_the_same_window(self) -> None:
        target = self.kitty.active_window()
        palette = open_picker(self, self.kitty, "commands")
        popup = self.leader_in(palette)
        before = self.kitty.window_ids()

        self.kitty.dispatch_keys([KeyPress.typing("g"), KeyPress.typing("o")])  # with the popup showing

        self.assertTrue(wait_until(lambda: popup not in self.kitty.window_ids(), POPUP_S), "the popup stayed open")
        picker = self.kitty.opened_since(before, timeout_s=5)
        assert picker is not None, f"the Workspace picker never opened; kitty's log:\n{self.kitty.log.read_text()}"
        self.assertIsNotNone(
            poll(lambda: shows(self.kitty, picker, "Workspace picker")), self.kitty.screen_text(picker)
        )
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertEqual(self.kitty.active_window(), target, "focus is back on the Target window")
        self.assertLogClean(self.kitty)

    def test_ctrl_space_g_o_at_once_in_the_palette_opens_the_workspace_picker_in_the_o_keys_call_and_keys_reach_it(
        self,
    ) -> None:
        """The palette hands its Target window back at the Leader press (zero-wait issue 03), so `o` opens the
        Workspace picker in its own call, before kitty removed the palette; `a` in that turn and `b` on the next
        (keys_then_a_and_b) reach the Workspace picker."""
        target = self.kitty.active_window()
        palette = open_picker(self, self.kitty, "commands")
        before = self.kitty.window_ids()
        g, o = (KeyPress.typing(key) for key in "go")

        handled = keys_then_a_and_b(self, self.kitty, [HELD, FOCUSED, LEADER, g, o], palette)

        self.assertEqual(len(handled.started), 1, "the Workspace picker did not start in o's call")
        picker = window_showing(self, self.kitty, before, "Workspace picker")
        self.assertTrue(wait_until(lambda: palette not in self.kitty.window_ids()), "the palette stayed open")
        self.assertEqual(self.kitty.active_window(), picker)
        assert_a_and_b_typed(self, self.kitty, picker)
        self.kitty.press("escape", picker)
        self.assertTrue(wait_until(lambda: picker not in self.kitty.window_ids()), "the picker stayed open")
        self.assertEqual(self.kitty.active_window(), target, "focus is back on the Target window")
        self.assertLogClean(self.kitty)

    def test_ctrl_space_g_o_in_the_workspace_picker_closes_it_and_opens_nothing(self) -> None:
        target = self.kitty.active_window()
        picker = open_picker(self, self.kitty, "workspaces")
        popup = self.leader_in(picker)
        before = self.kitty.window_ids()

        self.kitty.dispatch_keys([KeyPress.typing("g"), KeyPress.typing("o")])  # with the popup showing

        self.assertTrue(wait_until(lambda: popup not in self.kitty.window_ids(), POPUP_S), "the popup stayed open")
        self.assertIsNone(self.kitty.opened_since(before, timeout_s=1.5), "a Workspace picker opened again")
        self.assertEqual(self.kitty.active_window(), target, "focus is back on the Target window")
        self.assertLogClean(self.kitty)
