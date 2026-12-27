"""Live: kitty's tab bar shows each tab's Agent state right after its index, from this repo's two tab title templates,
an inactive tab in its Agent state's colour.

A private kitty runs this repo's `tab_title_template`, `active_tab_title_template`, tab foregrounds and `tab_bar.py`.
A shell in a window prints OSC 7501 reports (and the shell prompt mark, OSC 133;A) as an Agent and its shell would;
the titles are read as kitty renders them (KittyInstance.tab_titles), either with colours stripped or as runs of one
colour each. Each check of a kitty rule names it.
"""

from __future__ import annotations

import re
import unittest
from itertools import count
from typing import Final

from kitty_remote.live_testing import REPO, KittyInstance, LiveKittyTestCase, real_conf_line, wait_until
from live_support import skip_unless_live_workspaces
from test_tab_titles import (
    ACTIVE_FG,
    BELL,
    BELL_RED,
    BLOCKED,
    INACTIVE_FG,
    RED,
    STATE_COLOURS,
    STATE_SYMBOLS,
    TEMPLATES,
    TWO_BLOCKED,
    WORKING_42,
    YELLOW,
    colour_runs,
)

AGENT: Final = "agent"
"""The name of the background tab, which `{custom}` (tab_bar.py) shows as its title."""
_SGR: Final = re.compile(r"\x1b\[.+?[a-zA-Z]")
"""kitty's own pattern for the styling in a rendered tab title (kitty/tabs.py `start_tab_drag`)."""
_markers = count()


def title(kitty: KittyInstance, tab_id: int) -> str:
    """Tab `tab_id`'s title as the tab bar shows it, colours left out."""
    return _SGR.sub("", kitty.tab_titles()[tab_id])


def runs(kitty: KittyInstance, tab_id: int, tab_fg: str) -> tuple[tuple[str, str], ...]:
    """Tab `tab_id`'s title as (text, foreground) runs (test_tab_titles.colour_runs), for a tab whose foreground is
    `tab_fg`."""
    return colour_runs(kitty.tab_titles()[tab_id], tab_fg)


def run(kitty: KittyInstance, window_id: int, command: str) -> None:
    """Run `command` in the shell of window `window_id` and wait until the shell has run it and kitty has read its
    output. send-text writes to the window's pty: it is no key press, so it never makes an Agent Seen."""
    marker = f"ran-{next(_markers)}"
    payload = {"match": f"id:{window_id}", "data": f"text:{command}; echo {marker}\r"}
    kitty.client.call(kitty.address, "send-text", payload)
    if not wait_until(lambda: marker in kitty.screen_text(window_id).splitlines()):
        raise AssertionError(f"the shell in window {window_id} never ran {command!r}")


def report(kitty: KittyInstance, window_id: int, body: str) -> None:
    """Window `window_id` reports `body` (an OSC 7501 report, e.g. `state=blocked`) as an Agent does."""
    run(kitty, window_id, "printf '\\033]7501;" + body + "\\033\\\\'")


def prompt(kitty: KittyInstance, window_id: int) -> None:
    """The shell in window `window_id` marks a new prompt (OSC 133;A) as kitty's shell integration does at a command
    end."""
    run(kitty, window_id, "printf '\\033]133;A\\007'")


@skip_unless_live_workspaces
class LiveTabAgentStateTest(LiveKittyTestCase):
    def setUp(self) -> None:
        conf = tuple(
            real_conf_line(option) for option in (*TEMPLATES, "active_tab_foreground", "inactive_tab_foreground")
        )
        self.kitty = self.enterContext(
            KittyInstance.private(conf, prefix="ws-live-tab-state-", config_files=(REPO / "tab_bar.py",))
        )
        (self.first_window,) = self.kitty.window_ids()
        self.first_tab = self.kitty.tab_of(self.first_window)

    def tearDown(self) -> None:
        log = self.kitty.quiet_log()
        self.assertNotIn("Invalid tab title template", log, f"kitty refused a tab title template:\n{log}")
        self.assertLogClean(self.kitty)

    def background_window(self, *, next_to: int | None = None) -> int:
        """A new window in a new background tab named AGENT, or beside window `next_to` in its tab; its id."""
        before = self.kitty.window_ids()
        if next_to is None:
            self.kitty.action("launch", "--type=tab", "--keep-focus", f"--tab-title={AGENT}")
        else:
            self.kitty.action("launch", "--type=window", "--keep-focus", f"--next-to=id:{next_to}")
        window_id = self.kitty.opened_since(before)
        if window_id is None:
            raise AssertionError("the launched window never opened")
        return window_id

    def assertTitle(self, tab_id: int, expected: str, rule: str) -> None:
        """Tab `tab_id` shows `expected` (within a few seconds), else fail naming the kitty `rule` it rests on."""
        if not wait_until(lambda: title(self.kitty, tab_id) == expected):
            self.assertEqual(title(self.kitty, tab_id), expected, rule)

    def assertRuns(self, tab_id: int, tab_fg: str, expected: tuple[tuple[str, str], ...], rule: str) -> None:
        """Tab `tab_id`, whose foreground is `tab_fg`, shows the colour runs `expected` (within a few seconds), else
        fail naming the `rule` it rests on."""
        if not wait_until(lambda: runs(self.kitty, tab_id, tab_fg) == expected):
            self.assertEqual(runs(self.kitty, tab_id, tab_fg), expected, rule)

    def test_a_background_tab_shows_each_state_right_after_its_index(self) -> None:
        window = self.background_window()
        tab = self.kitty.tab_of(window)
        self.assertTitle(tab, f"2: {AGENT}", "a tab with no record reads as before, with no added space")
        for state, glyph in STATE_SYMBOLS.items():
            with self.subTest(state=state):
                report(self.kitty, window, f"state={state}")
                self.assertTitle(tab, f"2: {glyph}{AGENT}", f"kitty shows its {state} symbol after the index")
                report(self.kitty, window, "state=clear")
                self.assertTitle(tab, f"2: {AGENT}", "a cleared record leaves the title as before")
        report(self.kitty, window, "state=idle")
        self.assertTitle(tab, f"2: {AGENT}", "kitty shows no symbol for idle")

    def test_two_windows_in_the_most_urgent_state_show_kittys_count(self) -> None:
        first = self.background_window()
        second = self.background_window(next_to=first)
        tab = self.kitty.tab_of(first)
        self.assertEqual(self.kitty.tab_of(second), tab, "both windows sit in the background tab")
        report(self.kitty, first, "state=blocked")
        report(self.kitty, second, "state=working")
        self.assertTitle(tab, f"2: {BLOCKED}{AGENT}", "kitty shows the most urgent state among the tab's windows")
        report(self.kitty, second, "state=blocked")
        self.assertTitle(tab, f"2: {TWO_BLOCKED}{AGENT}", "kitty counts the windows in the most urgent state")

    def test_a_working_agent_shows_kittys_percentage(self) -> None:
        window = self.background_window()
        tab = self.kitty.tab_of(window)
        report(self.kitty, window, "state=working:progress=42")
        self.assertTitle(tab, f"2: {WORKING_42}{AGENT}", "kitty shows a working Agent's progress as a percentage")

    def test_the_active_tab_shows_the_symbol(self) -> None:
        before = title(self.kitty, self.first_tab)
        self.assertTrue(before.startswith("1: "), f"the active tab's title starts with its index: {before!r}")
        name = before.removeprefix("1: ")
        report(self.kitty, self.first_window, "state=blocked")
        self.assertTitle(self.first_tab, f"1: {BLOCKED}{name}", "the active tab shows kitty's symbol too")

    def test_the_bell_and_the_title_keep_their_places(self) -> None:
        window = self.background_window()
        tab = self.kitty.tab_of(window)
        report(self.kitty, window, "state=blocked")
        run(self.kitty, window, "printf '\\a'")
        self.assertTitle(tab, f"2: {BLOCKED}{BELL}{AGENT}", "the bell symbol and the title follow kitty's symbol")

    def test_the_symbol_goes_when_kitty_drops_the_record(self) -> None:
        window = self.background_window()
        tab = self.kitty.tab_of(window)
        for state in ("done", "error"):
            with self.subTest(state=state):
                self.kitty.focus_tab(self.first_tab)
                report(self.kitty, window, f"state={state}")
                prompt(self.kitty, window)
                self.assertTitle(
                    tab, f"2: {STATE_SYMBOLS[state]}{AGENT}", f"kitty keeps {state} past a prompt until Seen"
                )
                self.kitty.focus_tab(tab)
                self.assertTitle(tab, f"2: {AGENT}", f"kitty drops {state} once its window is Seen (gains focus)")
        for state in ("blocked", "working"):
            with self.subTest(state=state):
                self.kitty.focus_tab(self.first_tab)
                report(self.kitty, window, f"state={state}")
                self.kitty.focus_tab(tab)
                self.assertTitle(
                    tab, f"2: {STATE_SYMBOLS[state]}{AGENT}", f"kitty keeps {state} when its window is Seen"
                )
                prompt(self.kitty, window)
                self.assertTitle(tab, f"2: {AGENT}", f"kitty drops {state} at the command end (the next prompt)")

    def test_a_background_tab_draws_each_symbol_in_its_agent_states_colour(self) -> None:
        window = self.background_window()
        tab = self.kitty.tab_of(window)
        bare = ((f"2: {AGENT}", INACTIVE_FG),)
        self.assertRuns(tab, INACTIVE_FG, bare, "a tab with no record has no colour of its own")
        for state, glyph in STATE_SYMBOLS.items():
            with self.subTest(state=state):
                report(self.kitty, window, f"state={state}")
                colour = STATE_COLOURS[state]
                self.assertRuns(
                    tab,
                    INACTIVE_FG,
                    (("2: ", INACTIVE_FG), (glyph, colour), (AGENT, INACTIVE_FG)),
                    f"an inactive tab draws kitty's {state} symbol, the glyph the template keys on, in {colour}",
                )
                report(self.kitty, window, "state=clear")
                self.assertRuns(tab, INACTIVE_FG, bare, "a cleared record leaves the title as before")

    def test_the_count_and_the_percentage_share_the_symbols_colour(self) -> None:
        first = self.background_window()
        second = self.background_window(next_to=first)
        counted = self.kitty.tab_of(first)
        report(self.kitty, first, "state=blocked")
        report(self.kitty, second, "state=blocked")
        self.assertRuns(
            counted,
            INACTIVE_FG,
            (("2: ", INACTIVE_FG), (TWO_BLOCKED, RED), (AGENT, INACTIVE_FG)),
            "kitty's count of windows is part of the symbol, in the symbol's colour",
        )
        working = self.background_window()
        progressing = self.kitty.tab_of(working)
        report(self.kitty, working, "state=working:progress=42")
        self.assertRuns(
            progressing,
            INACTIVE_FG,
            (("3: ", INACTIVE_FG), (WORKING_42, YELLOW), (AGENT, INACTIVE_FG)),
            "kitty's percentage is part of the working symbol, in the symbol's colour",
        )

    def test_the_active_tab_draws_the_symbol_in_its_own_foreground(self) -> None:
        name = title(self.kitty, self.first_tab).removeprefix("1: ")
        report(self.kitty, self.first_window, "state=blocked")
        self.assertRuns(
            self.first_tab,
            ACTIVE_FG,
            ((f"1: {BLOCKED}{name}", ACTIVE_FG),),
            "the active tab draws kitty's symbol in active_tab_foreground",
        )

    def test_the_bell_keeps_its_colour_after_a_coloured_symbol(self) -> None:
        window = self.background_window()
        tab = self.kitty.tab_of(window)
        report(self.kitty, window, "state=blocked")
        run(self.kitty, window, "printf '\\a'")
        self.assertRuns(
            tab,
            INACTIVE_FG,
            (("2: ", INACTIVE_FG), (BLOCKED, RED), (BELL, BELL_RED), (AGENT, INACTIVE_FG)),
            "kitty parses the template for its bell field (template_has_field) and draws the bell in fmt.fg.red",
        )


if __name__ == "__main__":
    unittest.main()
