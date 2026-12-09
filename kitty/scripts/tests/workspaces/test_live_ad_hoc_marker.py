"""Live tests of the `+` on Ad-hoc Workspaces in the real Sidebar of a private kitty.

The Sidebar's screen text is compared exactly with the rendered view, as in
test_live_sidebar. Each test runs its own private kitty (live_support). Runs
only with WORKSPACES_LIVE=1 in a Wayland session.
"""

from __future__ import annotations

import os
import re
import socket
import time
from collections.abc import Callable
from typing import Final

from kitty_remote.live_testing import QUIET_S, settled
from kitty_workspaces.domain import WorkspaceRow
from kitty_workspaces.kitten_command import SAVE_RECIPE
from kitty_workspaces.nudge import nudge_address
from kitty_workspaces.row_codec import VERSION
from kitty_workspaces.sidebar_push import ROW_MAX_WAIT_S
from live_support import ALPHA, BETA, GAMMA
from test_live_sidebar import LiveSidebarTestCase, screen
from test_live_sidebar_push import parent_pid, window_pid

AD_HOC: Final = "scratch-api"
OTHER_AD_HOC: Final = "notes"
PUSH_BOUND_S: Final = 0.15
"""How soon a pushed change shows, the action included (test_live_sidebar_push)."""
_WATCH_S: Final = 1.0
_FRAME_POLL_S: Final = 0.005
_MARKED_ROW: Final = re.compile(r"[▸ ] *\d+\+")


def rows(active: str | None, *workspaces: tuple[str, int, bool]) -> tuple[WorkspaceRow, ...]:
    """The rows the Sidebar should show: (name, tab count, Ad-hoc) in Workspace order, `active` marked."""
    return tuple(
        WorkspaceRow(name, index, name == active, tab_count, ad_hoc)
        for index, (name, tab_count, ad_hoc) in enumerate(workspaces, start=1)
    )


class AdHocMarkerTestCase(LiveSidebarTestCase):
    def create(self, name: str) -> None:
        """Open the Ad-hoc Workspace `name` with one tab, as `g c` does."""
        self.kitty.workspaces.create(name, str(self.kitty.config_dir))

    def frames_during(self, step: Callable[[], None]) -> list[list[str]]:
        """Every distinct Sidebar screen seen while `step` runs and for _WATCH_S after it."""
        frames = [screen(self.kitty, self.sidebar)]
        step()
        deadline = time.monotonic() + _WATCH_S
        while time.monotonic() < deadline:
            frame = screen(self.kitty, self.sidebar)
            if frame != frames[-1]:
                frames.append(frame)
            time.sleep(_FRAME_POLL_S)
        return frames

    def assertRefreshedWithin(self, step: Callable[[], None], expected: tuple[WorkspaceRow, ...]) -> None:
        wanted = self.rendered(expected)
        started = time.monotonic()
        step()
        latency = self.assertShows(wanted, since=started)
        print(f" {latency * 1000:.0f} ms", end="", flush=True)
        self.assertLessEqual(latency, PUSH_BOUND_S, f"the Sidebar took {latency * 1000:.0f} ms")


class AdHocMarkerTest(AdHocMarkerTestCase):
    def test_an_ad_hoc_workspace_shows_the_marker_until_its_recipe_is_saved(self) -> None:
        self.open(ALPHA)
        self.show_sidebar(rows(ALPHA, (ALPHA, 2, False)))
        self.assertRefreshedWithin(lambda: self.create(AD_HOC), rows(AD_HOC, (ALPHA, 2, False), (AD_HOC, 1, True)))
        self.assertTrue(any(_MARKED_ROW.match(line) for line in screen(self.kitty, self.sidebar)))

        self.assertRefreshedWithin(
            lambda: self.kitty.kitten(SAVE_RECIPE), rows(AD_HOC, (ALPHA, 2, False), (AD_HOC, 1, False))
        )
        self.assertTrue((self.kitty.recipes_dir / f"{AD_HOC}.kitty-session").is_file())
        self.assertLogClean(self.kitty)

    def test_a_workspace_opened_from_a_recipe_never_shows_the_marker(self) -> None:
        self.create(AD_HOC)
        self.show_sidebar(rows(AD_HOC, (AD_HOC, 1, True)))
        steps: dict[str, Callable[[], None]] = {
            "open a recipe": lambda: self.open(ALPHA),
            "open another": lambda: self.open(BETA, GAMMA),
        }
        for name, step in steps.items():
            with self.subTest(step=name):
                frames = self.frames_during(step)
                strays = [line for frame in frames for line in frame if _MARKED_ROW.match(line) and AD_HOC not in line]
                self.assertEqual(strays, [], frames)
        expected = rows(GAMMA, (AD_HOC, 1, True), (ALPHA, 2, False), (BETA, 2, False), (GAMMA, 1, False))
        self.assertShows(self.rendered(expected))
        self.assertLogClean(self.kitty)

    def test_an_ad_hoc_workspace_closed_then_opened_from_a_recipe_saved_meanwhile_shows_no_marker(self) -> None:
        self.open(ALPHA)
        self.create(AD_HOC)
        self.show_sidebar(rows(AD_HOC, (ALPHA, 2, False), (AD_HOC, 1, True)))
        self.close_active_workspace()
        self.assertShows(self.rendered(rows(None, (ALPHA, 2, False))))
        self.kitty.add_recipe(AD_HOC, 2)  # saved where kitty does not hear of it

        frames = self.frames_during(lambda: self.open(AD_HOC))

        self.assertEqual([line for frame in frames for line in frame if _MARKED_ROW.match(line)], [])
        self.assertShows(self.rendered(rows(AD_HOC, (ALPHA, 2, False), (AD_HOC, 2, False))))


class SidebarOwnReadTest(AdHocMarkerTestCase):
    def test_the_start_up_read_marks_ad_hoc_workspaces(self) -> None:
        self.open(ALPHA)
        self.create(AD_HOC)
        self.open(BETA)
        self.create(OTHER_AD_HOC)
        expected = rows(OTHER_AD_HOC, (ALPHA, 2, False), (AD_HOC, 1, True), (BETA, 2, False), (OTHER_AD_HOC, 1, True))
        self.show_sidebar(expected)
        self.assertEqual(settled(lambda: screen(self.kitty, self.sidebar), QUIET_S), self.rendered(expected))

    def test_a_read_after_a_message_it_cannot_decode_lists_the_recipes_itself(self) -> None:
        self.open(ALPHA)
        self.create(AD_HOC)
        self.show_sidebar(rows(AD_HOC, (ALPHA, 2, False), (AD_HOC, 1, True)))
        time.sleep(3 * ROW_MAX_WAIT_S)  # the push from docking the Sidebar has landed
        self.kitty.add_recipe(AD_HOC, 1)  # kitty's row step does not list again: no new name, no `g s`

        kitty_pid = parent_pid(window_pid(self.kitty, self.sidebar))
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sender:
            sender.sendto(bytes([VERSION + 1, 0]), nudge_address(os.getuid(), kitty_pid))

        self.assertShows(self.rendered(rows(AD_HOC, (ALPHA, 2, False), (AD_HOC, 1, False))))
