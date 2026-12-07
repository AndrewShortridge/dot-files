"""Chord spec key names and the characters they type, both ways. Pure, no I/O, stdlib only.

The one owner of the table for every feature here: the which-key popup
(kittens/which_key_nav.py reads typed text into key names and shows the keys)
and the Command palette (scripts/pickers/commands.py shows Leader chords).

This table (plus the uppercase-letter rule in char_to_key) is how every key
that produces text reaches the which-key trie. kitty's Handler.on_key_event
hands any key event that carries text to on_text, with or without the keyboard
protocol, so which-key never sees a printable key as a key. A key whose spec
name differs from its glyph therefore needs an entry here: without one the
glyph passes through as itself, misses the trie and the chord silently does
nothing (the `/` chord was dead this way until "/" was added). `?` is
`shift+slash`, the US-layout shifted form of the `slash` key.
scripts/tests/which_key/test_cutover.py fails for any spec key this cannot
reach.
"""

from __future__ import annotations

from typing import Final

_CHAR_TO_KEY: Final = {"|": "bar", "-": "minus", "/": "slash", "[": "left_bracket", "?": "shift+slash"}
_KEY_TO_DISPLAY: Final = {name: char for char, name in _CHAR_TO_KEY.items()}
"""The inverse, derived so the two cannot drift."""
_SHIFT: Final = "shift+"


def char_to_key(char: str | None) -> str:
    """The Chord spec key name for a typed character: `|` is `bar`, `?` is `shift+slash`, `H` is `shift+h`.

    Anything else passes through as itself; no text (empty or None) gives "", which which-key treats as no key.
    """
    if not char:
        return ""
    if char in _CHAR_TO_KEY:
        return _CHAR_TO_KEY[char]
    if len(char) == 1 and char.isascii() and char.isalpha() and char.isupper():
        return _SHIFT + char.lower()
    return char


def display_key(name: str) -> str:
    """The character a Chord spec key types, the inverse of char_to_key: `slash` is `/`, `shift+s` is `S`.

    Anything else (plain letters, other key names) shows as itself.
    """
    if name in _KEY_TO_DISPLAY:
        return _KEY_TO_DISPLAY[name]
    rest = name.removeprefix(_SHIFT)
    if rest != name and len(rest) == 1 and rest.isascii() and rest.isalpha():
        return rest.upper()
    return name
