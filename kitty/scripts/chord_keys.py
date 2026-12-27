"""How a Chord spec key name shows: the character the key types. Pure, no I/O, stdlib only.

The one owner of the table for every feature that shows a Leader chord's keys: the Which-key popup (the launcher's
level builder reads display_key through kittens/which_key_nav.py) and the Command palette
(scripts/pickers/commands.py). kitty itself matches each key the chord's mode holds, by kitty's name for it.
"""

from __future__ import annotations

from typing import Final

_KEY_TO_DISPLAY: Final = {"bar": "|", "minus": "-", "slash": "/", "left_bracket": "[", "shift+slash": "?"}
"""The Chord spec key names that show as another character than their name; `?` is `shift+slash`, the US-layout
shifted form of the `slash` key."""
_SHIFT: Final = "shift+"


def display_key(name: str) -> str:
    """The character a Chord spec key types: `slash` is `/`, `shift+s` is `S`.

    Anything else (plain letters, other key names) shows as itself.
    """
    if name in _KEY_TO_DISPLAY:
        return _KEY_TO_DISPLAY[name]
    rest = name.removeprefix(_SHIFT)
    if rest != name and len(rest) == 1 and rest.isascii() and rest.isalpha():
        return rest.upper()
    return name
