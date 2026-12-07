"""Live which-key popup tests: the floating box, chords run against the Target window and failing chords, through the
ctrl+space map in a private kitty.

Each test opens the popup as the ctrl+space map does (live_testing.open_which_key: the float kitten launching the
which-key overlay, both from this checkout) and types into it, so the popup and the run of its chord go the way the
user's do. The private kitty has no Workspace watcher: the popup needs none. Runs only with WHICH_KEY_LIVE=1 in a
Wayland session.
"""

from __future__ import annotations

from typing import Final

from kitty_float.protocol import BOX_VAR, BoxSize, parse
from kitty_remote.live_testing import KittyInstance, LiveKittyTestCase, open_which_key, skip_unless_live, wait_until
from which_key_live import checkout_ctrl_space, which_key_copy, which_key_with_chord

BROKEN_ERROR: Final = "broken on purpose"


@skip_unless_live("WHICH_KEY_LIVE")
class LiveWhichKeyTestCase(LiveKittyTestCase):
    kitty: KittyInstance

    def setUp(self) -> None:
        # open_which_key runs the ctrl+space map it reads from kitty.conf: this checkout's.
        self.enterContext(checkout_ctrl_space())
        self.kitty = self.enterContext(KittyInstance.private(prefix="which-key-live-"))
        # The compositor re-tiles a new kitty window; the box is sized from the settled tab area.
        self.kitty.settle()


class WhichKeyBoxTest(LiveWhichKeyTestCase):
    def shown_box(self, popup: int) -> tuple[BoxSize | None, BoxSize, list[str]]:
        """The box the popup asked for, the size its window has, and the rows on its screen."""
        window = self.kitty.window(popup)
        assert window is not None, "the popup closed"
        asked = parse(window["user_vars"].get(BOX_VAR, ""))
        return asked, BoxSize(*self.kitty.size(popup)), self.kitty.screen_text(popup).splitlines()

    def assertShowsBox(self, popup: int, title: str) -> None:
        """The popup's window has the size it asked for and its screen is that box, framed under `title`."""

        def framed() -> bool:
            asked, size, rows = self.shown_box(popup)
            return asked == size and len(rows) == size.lines and rows[0].startswith(f"╭─ {title} ")

        settled = wait_until(framed)
        asked, size, rows = self.shown_box(popup)
        self.assertTrue(settled, f"asked {asked}, got {size}, showing {rows[:1]}")
        self.assertEqual(rows[-1], "╰" + "─" * (size.columns - 2) + "╯")
        self.assertTrue(all(row.startswith("│") and row.endswith("│") for row in rows[1:-1]), rows)

    def test_the_box_appears_at_the_size_it_asks_for_and_follows_the_level(self) -> None:
        popup = open_which_key(self.kitty, which_key_copy(self.kitty))
        self.assertShowsBox(popup, "which-key")
        root, _, _ = self.shown_box(popup)

        self.kitty.press("g")
        self.assertShowsBox(popup, "which-key g")
        group, _, _ = self.shown_box(popup)
        self.assertNotEqual(group, root)

        self.kitty.press("escape")
        self.assertTrue(wait_until(lambda: self.kitty.window(popup) is None), "the popup stayed open")
        self.assertLogClean(self.kitty)


class WhichKeyRunTest(LiveWhichKeyTestCase):
    def test_c_closes_the_target_window_not_the_popup(self) -> None:
        (target,) = self.kitty.window_ids()
        self.kitty.action("launch", "--location=vsplit")
        other = self.kitty.opened_since({target})
        assert other is not None, "the second pane never opened"
        self.kitty.focus_window(target)
        popup = open_which_key(self.kitty, which_key_copy(self.kitty))

        self.kitty.press("c", popup)

        self.assertTrue(wait_until(lambda: self.kitty.window_ids() == {other}), self.kitty.window_ids())
        self.assertLogClean(self.kitty)


class WhichKeyRunErrorTest(LiveWhichKeyTestCase):
    def error_window_after(self, key: str, action: str) -> str:
        """What kitty's error window shows once `key`, a chord for `action`, is typed into the popup."""
        open_which_key(self.kitty, which_key_with_chord(self.kitty, key, action))
        before = self.kitty.window_ids()

        self.kitty.press(key)

        # The popup is gone by now: the only new window is kitty's error window.
        window_id = self.kitty.opened_since(before, timeout_s=5)
        assert window_id is not None, "no error window opened"
        self.assertTrue(wait_until(lambda: self.kitty.screen_text(window_id).strip() != ""))
        return self.kitty.screen_text(window_id)

    def test_a_failing_action_shows_its_error_in_kittys_error_window(self) -> None:
        broken = self.kitty.config_dir / "broken_kitten.py"
        broken.write_text(f"raise RuntimeError({BROKEN_ERROR!r})\n")

        shown = self.error_window_after("z", f"kitten {broken}")

        self.assertIn(BROKEN_ERROR, shown)

    def test_an_action_kitty_runs_nothing_for_shows_in_kittys_error_window(self) -> None:
        shown = self.error_window_after("z", "bogus_action")

        self.assertIn("kitty ran nothing for `bogus_action`", " ".join(shown.split()))
