"""Live which-key popup tests: the floating box and a failing chord, through the ctrl+space map in a private kitty.

Each test opens the popup as the ctrl+space map does (live_testing.open_which_key: the float kitten launching the
which-key overlay) and types into it, so the popup and its dispatch run the way the user's do. The private kitty
has no Workspace watcher: the popup needs none. Runs only with WHICH_KEY_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Final

from kitty_float.protocol import BOX_VAR, BoxSize, parse
from kitty_remote.live_testing import (
    REPO,
    WHICH_KEY,
    KittyInstance,
    LiveKittyTestCase,
    open_which_key,
    skip_unless_live,
    wait_until,
)

BROKEN_ERROR: Final = "broken on purpose"


def which_key_with_chord(kitty: KittyInstance, key: str, action: str) -> Path:
    """A copy of the which-key kitten in the instance's config dir, its spec ending in one more top-level chord; its which_key.py."""
    root = kitty.config_dir / "which-key"
    kittens = root / "kittens"
    shutil.copytree(WHICH_KEY.parent, kittens, ignore=shutil.ignore_patterns("__pycache__"))
    # The kitten imports the Workspace model from <its dir>/../scripts.
    (root / "scripts").symlink_to(REPO / "scripts")
    chord = {"key": key, "action": action, "desc": action}
    with (kittens / "which_key_spec.py").open("a") as spec:
        spec.write(f"\nSPEC.append({chord!r})\n")
    return kittens / WHICH_KEY.name


@skip_unless_live("WHICH_KEY_LIVE")
class LiveWhichKeyTestCase(LiveKittyTestCase):
    kitty: KittyInstance

    def setUp(self) -> None:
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
        popup = open_which_key(self.kitty)
        self.assertShowsBox(popup, "which-key")
        root, _, _ = self.shown_box(popup)

        self.kitty.press("g")
        self.assertShowsBox(popup, "which-key g")
        group, _, _ = self.shown_box(popup)
        self.assertNotEqual(group, root)

        self.kitty.press("escape")
        self.assertTrue(wait_until(lambda: self.kitty.window(popup) is None), "the popup stayed open")
        self.assertLogClean(self.kitty)


class WhichKeyDispatchErrorTest(LiveWhichKeyTestCase):
    def dispatch_log(self) -> Path:
        """The which-key dispatch log under the private kitty's XDG_CACHE_HOME."""
        return self.kitty.config_dir / "cache" / "which_key" / "dispatch.log"

    def test_a_failing_action_shows_its_error_in_kitty_and_logs_it(self) -> None:
        broken = self.kitty.config_dir / "broken_kitten.py"
        broken.write_text(f"raise RuntimeError({BROKEN_ERROR!r})\n")
        action = f"kitten {broken}"
        open_which_key(self.kitty, which_key_with_chord(self.kitty, "z", action))
        before = self.kitty.window_ids()

        self.kitty.press("z")

        # The popup is gone by now: the only new window is the failure report.
        window_id = self.kitty.opened_since(before, timeout_s=5)
        assert window_id is not None, "no failure window opened"
        self.assertTrue(wait_until(lambda: BROKEN_ERROR in self.kitty.screen_text(window_id)))
        shown = self.kitty.screen_text(window_id)
        self.assertIn(f"which-key: `{action}` failed:", shown)
        self.assertIn(str(self.dispatch_log()), shown)
        logged = self.dispatch_log().read_text()
        self.assertIn(f"which-key: `{action}` failed:", logged)
        self.assertIn(BROKEN_ERROR, logged)
