"""Tab titles: both of kitty.conf's tab title templates show kitty's Agent state symbol right after the tab index,
an inactive tab in its Agent state's colour.

The templates are rendered here as kitty renders them (kitty/tab_bar.py `evaluate_title_template`): an f-string
evaluated with kitty's safe builtins, the bell, activity and secure-input symbols prepended only when a template
lacks them, colours either left out or written as kitty writes them (kitty/tab_bar.py `ColorFormatter`). The Agent
state symbol is the text kitty's `{tab.program_status}` field gives (kitty/program_status.py `status_symbol` and
`combined_status_symbol`); the live test pins those texts and their colours against a real kitty.
"""

from __future__ import annotations

import re
import string
import unittest
from dataclasses import dataclass
from typing import Final

from kitty_remote.live_testing import real_conf_line


def conf_value(option: str) -> str:
    """The value of kitty.conf's `option`, one pair of outer quotes stripped as kitty's option parser does."""
    try:
        line = real_conf_line(option)
    except StopIteration:
        raise AssertionError(f"kitty.conf no longer sets {option}") from None
    value = line.removeprefix(option).strip()
    for quote in "'\"":
        if value.startswith(quote) and value.endswith(quote):
            return value[1:-1]
    return value


TEMPLATES: Final = ("tab_title_template", "active_tab_title_template")

BLOCKED: Final = "\uf071  "
ERROR: Final = "\ue654  "
DONE: Final = "\uf00c  "
WORKING: Final = "\uf110  "
TWO_BLOCKED: Final = "\uf071  2 "
"""Two windows in the tab whose most urgent Agent state is blocked: kitty counts windows past one."""
WORKING_42: Final = "\uf110  42% "
"""A working Agent that reports progress 42: kitty shows the percentage for working only."""
STATE_SYMBOLS: Final = {"blocked": BLOCKED, "error": ERROR, "done": DONE, "working": WORKING}
"""Each Agent state's symbol in a tab title, for a tab with one window."""
AGENT_STATE_SYMBOLS: Final = {**STATE_SYMBOLS, "two blocked": TWO_BLOCKED, "working at 42%": WORKING_42}

BELL: Final = "🔔 "
"""kitty's default `bell_on_tab`, which this repo's kitty.conf keeps."""
ACTIVITY: Final = "●"
SECURE_INPUT: Final = "🔑"

RED: Final = "color1"
"""ANSI red, the palette slot `fmt.fg.color1`, so it follows kitty's colours: blocked and error."""
YELLOW: Final = "color3"
"""ANSI yellow, `fmt.fg.color3`: working."""
BLUE: Final = "color4"
"""ANSI blue, `fmt.fg.color4`: done."""
STATE_COLOURS: Final = {"blocked": RED, "error": RED, "done": BLUE, "working": YELLOW}
"""Each Agent state's colour on an inactive tab."""
AGENT_STATE_COLOURS: Final = {**STATE_COLOURS, "two blocked": RED, "working at 42%": YELLOW}
"""The colour of each of AGENT_STATE_SYMBOLS on an inactive tab: the count and the percentage share the symbol's."""
BELL_RED: Final = "#ff0000"
"""kitty's `fmt.fg.red`, in which the templates draw the bell, activity and secure-input symbols: X11 red."""
ACTIVE_FG: Final = conf_value("active_tab_foreground").lower()
"""This repo's foreground of the active tab, in which kitty draws a title's text before any colour of its own."""
INACTIVE_FG: Final = conf_value("inactive_tab_foreground").lower()
"""This repo's foreground of an inactive tab."""

_SAFE_BUILTINS: Final = {
    "max": max,
    "min": min,
    "str": str,
    "repr": repr,
    "abs": abs,
    "len": len,
    "chr": chr,
    "ord": ord,
    "re": re,
}
_DEFAULT_PREFIX_FIELDS: Final = ("bell_symbol", "activity_symbol", "secure_input_symbol")
_X11_COLOURS: Final = {"red": "#ff0000", "yellow": "#ffff00", "blue": "#0000ff"}
"""The colours kitty's `fmt.fg.<name>` gives for the names a template might mistake for ANSI ones."""
_FOREGROUND: Final = re.compile(r"\x1b\[([0-9:;]*)m")
"""An SGR sequence in a rendered title, its parameters captured."""


class _NoColours:
    """`fmt.fg` / `fmt.bg`: every colour renders as nothing, so a title reads as its text."""

    def __getattr__(self, _name: str) -> str:
        return ""


def _truecolour(rrggbb: str) -> str:
    """The SGR kitty writes for the foreground `#rrggbb`."""
    red, green, blue = (int(rrggbb[i : i + 2], 16) for i in (1, 3, 5))
    return f"\x1b[38:2:{red}:{green}:{blue}m"


class _Colours:
    """`fmt.fg`: each foreground as the SGR kitty writes for it (kitty/tab_bar.py `ColorFormatter`), `tab` being the
    tab's own foreground."""

    def __init__(self, tab_fg: str) -> None:
        self._tab_fg = tab_fg

    def __getattr__(self, name: str) -> str:
        if name == "default":
            return "\x1b[39m"
        if name == "tab":
            return _truecolour(self._tab_fg)
        if name.startswith("color"):
            return f"\x1b[38:5:{int(name.removeprefix('color'))}m"
        if name.startswith("_"):
            return _truecolour(f"#{name[1:]}")
        if name in _X11_COLOURS:
            return _truecolour(_X11_COLOURS[name])
        raise AttributeError(f"{name} is not a valid color")


class _Styles:
    """`fmt`: foregrounds from `fg` (as kitty writes them, or all as nothing); backgrounds and attributes (bold,
    italic, reset) render as nothing."""

    def __init__(self, fg: _Colours | _NoColours) -> None:
        self.fg = fg
        self.bg = _NoColours()

    def __getattr__(self, _name: str) -> str:
        return ""


@dataclass(frozen=True, slots=True)
class _TabFields:
    """`tab` in a template: kitty's TabAccessor, of which the templates read the Agent state symbol."""

    program_status: str


@dataclass(frozen=True, slots=True)
class Tab:
    """What a tab gives its title template: its index, symbols, layout and `{custom}` title."""

    agent_state: str = ""
    """The text of `{tab.program_status}`: one of the symbols above, empty without a record."""
    bell: str = ""
    activity: str = ""
    secure_input: str = ""
    title: str = "kitty-config"
    index: int = 3
    layout_name: str = "tall"
    num_window_groups: int = 1


def rendered(title_template: str, tab: Tab, *, tab_fg: str | None = None) -> str:
    """The tab's title from `title_template`, as kitty renders it for a tab whose foreground is `tab_fg` (`#rrggbb`),
    with its colours left out when no `tab_fg` is given."""
    symbols = {"bell_symbol": tab.bell, "activity_symbol": tab.activity, "secure_input_symbol": tab.secure_input}
    fields = {name for _, name, _, _ in string.Formatter().parse(title_template) if name}
    prefix = "".join(
        f"{{{name}}}" for name in _DEFAULT_PREFIX_FIELDS if symbols[name] and not any(name in f.split() for f in fields)
    )
    if prefix:
        title_template = f"{{fmt.fg.red}}{prefix}{{fmt.fg.tab}}{title_template}"
    names: dict[str, object] = {
        "index": tab.index,
        "layout_name": tab.layout_name,
        "num_windows": tab.num_window_groups,
        "num_window_groups": tab.num_window_groups,
        "title": tab.title,
        "tab": _TabFields(tab.agent_state),
        "fmt": _Styles(_NoColours() if tab_fg is None else _Colours(tab_fg)),
        "custom": tab.title,
        "max_title_length": 0,
        "keyboard_mode": "",
        **symbols,
    }
    code = compile(f'f"""{title_template}"""', "<template>", "eval")
    title = eval(code, {"__builtins__": _SAFE_BUILTINS}, names)
    if not isinstance(title, str):
        raise AssertionError(f"the template rendered {title!r}, not text")
    return title


def _colour_of(sgr: str) -> str:
    """The foreground an SGR sequence's parameters `sgr` set: `colorN`, `#rrggbb` or `default`."""
    match sgr.split(":"):
        case ["39"]:
            return "default"
        case ["38", "5", slot]:
            return f"color{slot}"
        case ["38", "2", red, green, blue]:
            return "#" + "".join(f"{int(part):02x}" for part in (red, green, blue))
        case _:
            raise AssertionError(f"a tab title sets SGR {sgr!r}, which is no foreground colour")


def colour_runs(title: str, tab_fg: str) -> tuple[tuple[str, str], ...]:
    """`title`'s text as (text, foreground) runs: `colorN` for an ANSI palette slot, `#rrggbb` for a truecolor,
    `default` for the default. Text before any colour is in the tab's foreground `tab_fg`, which kitty sets before
    it draws a title. Empty runs are left out and neighbouring runs of one colour joined, as they look drawn."""
    parts = _FOREGROUND.split(title)
    colours = (tab_fg, *(_colour_of(sgr) for sgr in parts[1::2]))
    runs: list[tuple[str, str]] = []
    for text, colour in zip(parts[::2], colours, strict=True):
        if not text:
            continue
        if runs and runs[-1][1] == colour:
            runs[-1] = (runs[-1][0] + text, colour)
        else:
            runs.append((text, colour))
    return tuple(runs)


def inactive(tab: Tab) -> tuple[tuple[str, str], ...]:
    """An inactive tab's title from kitty.conf's `tab_title_template`, as colour runs."""
    return colour_runs(rendered(conf_value("tab_title_template"), tab, tab_fg=INACTIVE_FG), INACTIVE_FG)


def active(tab: Tab) -> tuple[tuple[str, str], ...]:
    """The active tab's title from kitty.conf's `active_tab_title_template`, as colour runs."""
    return colour_runs(rendered(conf_value("active_tab_title_template"), tab, tab_fg=ACTIVE_FG), ACTIVE_FG)


class TabTitleTemplateTest(unittest.TestCase):
    def test_the_agent_state_comes_right_after_the_index(self) -> None:
        for option in TEMPLATES:
            for state, symbol in AGENT_STATE_SYMBOLS.items():
                with self.subTest(option=option, state=state):
                    self.assertEqual(rendered(conf_value(option), Tab(agent_state=symbol)), f"3: {symbol}kitty-config")

    def test_a_tab_with_no_record_reads_as_before(self) -> None:
        for option in TEMPLATES:
            with self.subTest(option=option):
                self.assertEqual(rendered(conf_value(option), Tab()), "3: kitty-config")
                self.assertEqual(rendered(conf_value(option), Tab(bell=BELL)), f"3: {BELL}kitty-config")

    def test_bell_activity_and_secure_input_keep_their_places(self) -> None:
        for option in TEMPLATES:
            for state, symbol in (("no record", ""), ("blocked", BLOCKED)):
                with self.subTest(option=option, state=state):
                    tab = Tab(agent_state=symbol, bell=BELL, activity=ACTIVITY, secure_input=SECURE_INPUT)
                    self.assertEqual(
                        rendered(conf_value(option), tab), f"3: {symbol}{BELL}{ACTIVITY}{SECURE_INPUT}kitty-config"
                    )

    def test_the_active_tab_keeps_its_stack_mark_after_the_title(self) -> None:
        tab = Tab(agent_state=BLOCKED, layout_name="stack", num_window_groups=2)
        self.assertEqual(rendered(conf_value("active_tab_title_template"), tab), f"3: {BLOCKED}kitty-config ⧉2")


class TabSymbolColourTest(unittest.TestCase):
    def test_an_inactive_tab_draws_the_symbol_in_its_agent_states_ansi_colour(self) -> None:
        for state, symbol in AGENT_STATE_SYMBOLS.items():
            with self.subTest(state=state):
                self.assertEqual(
                    inactive(Tab(agent_state=symbol)),
                    (("3: ", INACTIVE_FG), (symbol, AGENT_STATE_COLOURS[state]), ("kitty-config", INACTIVE_FG)),
                )

    def test_the_active_tab_draws_the_symbol_in_its_own_foreground(self) -> None:
        for state, symbol in AGENT_STATE_SYMBOLS.items():
            with self.subTest(state=state):
                self.assertEqual(active(Tab(agent_state=symbol)), ((f"3: {symbol}kitty-config", ACTIVE_FG),))

    def test_a_tab_with_no_record_has_no_colour_of_its_own(self) -> None:
        self.assertEqual(inactive(Tab()), (("3: kitty-config", INACTIVE_FG),))
        self.assertEqual(active(Tab()), (("3: kitty-config", ACTIVE_FG),))
        self.assertEqual(
            inactive(Tab(bell=BELL)), (("3: ", INACTIVE_FG), (BELL, BELL_RED), ("kitty-config", INACTIVE_FG))
        )

    def test_bell_activity_and_secure_input_keep_their_colour(self) -> None:
        tab = Tab(agent_state=BLOCKED, bell=BELL, activity=ACTIVITY, secure_input=SECURE_INPUT)
        symbols = BELL + ACTIVITY + SECURE_INPUT
        self.assertEqual(
            inactive(tab),
            (("3: ", INACTIVE_FG), (BLOCKED, RED), (symbols, BELL_RED), ("kitty-config", INACTIVE_FG)),
        )
        self.assertEqual(active(tab), ((f"3: {BLOCKED}", ACTIVE_FG), (symbols, BELL_RED), ("kitty-config", ACTIVE_FG)))

    def test_a_glyph_kitty_never_draws_fails_the_inactive_template(self) -> None:
        # kitty catches the error, logs "Invalid tab title template" and shows the bare title: loud, not uncoloured.
        with self.assertRaises(ValueError):
            rendered(conf_value("tab_title_template"), Tab(agent_state="?  "), tab_fg=INACTIVE_FG)


if __name__ == "__main__":
    unittest.main()
