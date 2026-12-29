"""The Leader chord kitten's arguments: the kitty actions the mode runs to hand a key back to the kitten, and their
reading.

`args` = [kitten path] is the press. `args` = [kitten path, `key`, key name] is a key the mode matched, handed back by
the mode's own action for it (key_action). `args` = [kitten path, `shortcut`, encoded action] is one of kitty's root
shortcuts the mode matched, handed back by the mode's copy of it with the shortcut's own action, base64url-encoded
(shortcut_action), not shell-quoted: kitty expands `~` and `$VAR` in each word of a kitten's arguments
(kitty.conf.utils.to_cmdline), which would change an action holding them.
"""

from __future__ import annotations

import base64
import shlex
from pathlib import Path
from typing import Final

USAGE: Final = "usage: leader_chord_kitten.py [key KEY_NAME | shortcut ENCODED_ACTION]"


def chord_spec(kitten: str) -> Path:
    """The Chord spec the kitten at path `kitten` (args[0], as kitty.conf's map writes it, not resolved) runs:
    kittens/which_key_spec.py beside the kitten's directory, so a copy of kittens/ beside a link to scripts/ runs its
    own Chord spec."""
    return Path(kitten).parent.parent / "kittens" / "which_key_spec.py"


def key_action(kitten: str, key: str) -> str:
    """The kitty action the mode runs for the key named `key`: the kitten at path `kitten`, told the key."""
    return _kitten_action(kitten, "key", shlex.quote(key))


def shortcut_action(kitten: str, definition: str) -> str:
    """The kitty action the mode's copy of a kitty root shortcut runs, `definition` being the shortcut's own action:
    the kitten at path `kitten`, told that action."""
    return _kitten_action(kitten, "shortcut", base64.urlsafe_b64encode(definition.encode()).decode())


def shortcut_definition(encoded: str) -> str:
    """The shortcut's own action that shortcut_action encoded as `encoded`.

    Raises binascii.Error when `encoded` is padded wrong or holds a character neither base64url nor base64 uses (it
    reads base64's `+` and `/` as base64url's `-` and `_`, and drops nothing), and UnicodeDecodeError when it decodes
    to no UTF-8 text.
    """
    return base64.b64decode(encoded, altchars=b"-_", validate=True).decode()


def _kitten_action(kitten: str, verb: str, argument: str) -> str:
    """The kitty action running the kitten at path `kitten` with arguments `verb` and `argument`."""
    return f"kitten {shlex.quote(kitten)} {verb} {argument}"
