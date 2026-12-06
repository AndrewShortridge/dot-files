"""Terminal input: the bytes kitty sends the Sidebar's tty, decoded into key, mouse and focus events. Pure, no I/O.

The terminal adapter turns on kitty's keyboard protocol with its
"disambiguate" flag (`CSI > 1 u`), so the Esc key arrives as `CSI 27 u` and
never as a lone ESC byte. Every ESC therefore starts an escape sequence, and a
sequence split across reads is kept until the rest arrives: no timing decides
between Esc and the start of a sequence. Decoded:

- printable ASCII as itself, CR as Enter, `CSI 13 u` / `CSI 27 u` as Enter / Esc,
  `CSI 57414 u` (keypad Enter) as Enter
- `CSI A` / `CSI B` as the Up / Down arrows
- SGR mouse reports `CSI < button ; x ; y M` (press) or `m` (release)
- focus reports `CSI I` (in) and `CSI O` (out)

Caps Lock and Num Lock never change a key: kitty reports them among the
modifiers once the keyboard protocol is on. Keys with any other modifier
(Shift, Alt, Ctrl, Super, ...), every other byte (non-ASCII text included)
and every other sequence decode to nothing. An ESC not followed by `[` is
dropped on its own, and a malformed CSI up to the byte that breaks it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, TypeAlias

ENTER: Final = "enter"
ESCAPE: Final = "escape"
UP: Final = "up"
DOWN: Final = "down"

LEFT_BUTTON: Final = 0

_ESC: Final = 0x1B
_CSI: Final = b"\x1b["
_MODIFIER_BITS: Final = 4 | 8 | 16  # Shift, Alt, Ctrl in an xterm mouse button code
_LOCK_BITS: Final = 64 | 128  # Caps Lock, Num Lock in a kitty keyboard-protocol modifier field
_CSI_U_KEYS: Final = {13: ENTER, 27: ESCAPE, 57414: ENTER}
_ARROWS: Final = {ord("A"): UP, ord("B"): DOWN}


@dataclass(frozen=True, slots=True)
class Key:
    name: str
    """A printable ASCII character, or ENTER, ESCAPE, UP or DOWN."""


@dataclass(frozen=True, slots=True)
class Mouse:
    button: int
    """xterm button code without the modifier bits: LEFT_BUTTON, 1 middle, 2 right, 64/65 wheel; +32 on motion."""
    x: int
    """0-based cell column."""
    y: int
    """0-based cell line."""
    pressed: bool


@dataclass(frozen=True, slots=True)
class Focus:
    focused: bool


InputEvent: TypeAlias = Key | Mouse | Focus


class InputDecoder:
    """Decodes a stream read in arbitrary chunks; a sequence cut by a read completes on a later one."""

    def __init__(self) -> None:
        self._pending = b""

    def feed(self, data: bytes) -> list[InputEvent]:
        """The events completed by `data`, in order."""
        buffer = self._pending + data
        events: list[InputEvent] = []
        position = 0
        while position < len(buffer):
            if buffer[position] != _ESC:
                end, event = position + 1, _byte_key(buffer[position])
            else:
                sequence_end = _sequence_end(buffer, position)
                if sequence_end is None:
                    break
                end, event = sequence_end, _sequence_event(buffer[position:sequence_end])
            if event is not None:
                events.append(event)
            position = end
        self._pending = buffer[position:]
        return events


def _byte_key(byte: int) -> Key | None:
    if byte == ord("\r"):
        return Key(ENTER)
    return Key(chr(byte)) if 0x20 <= byte < 0x7F else None


def _sequence_end(buffer: bytes, start: int) -> int | None:
    """End of the escape sequence at `start`; None when it is still incomplete."""
    if start + 1 == len(buffer):
        return None
    if buffer[start + 1] != ord("["):
        return start + 1
    for position in range(start + 2, len(buffer)):
        byte = buffer[position]
        if 0x40 <= byte <= 0x7E:  # final byte
            return position + 1
        if not 0x20 <= byte <= 0x3F:  # neither parameter nor intermediate byte: malformed
            return position
    return None


def _sequence_event(sequence: bytes) -> InputEvent | None:
    if not sequence.startswith(_CSI) or len(sequence) < 3 or not 0x40 <= sequence[-1] <= 0x7E:
        return None
    body, final = sequence[2:-1], sequence[-1]
    if body.startswith(b"<") and final in b"Mm":
        return _mouse(body[1:], pressed=final == ord("M"))
    if not body and final in b"IO":
        return Focus(focused=final == ord("I"))
    key = _unmodified_key_code(body)
    if final == ord("u"):
        name = _CSI_U_KEYS.get(key) if key is not None else None
    else:
        name = _ARROWS.get(final) if key == 1 else None
    return Key(name) if name is not None else None


def _mouse(body: bytes, *, pressed: bool) -> Mouse | None:
    numbers = _numbers(body)
    if numbers is None or len(numbers) != 3:
        return None
    code, x, y = numbers
    return Mouse(button=code & ~_MODIFIER_BITS, x=x - 1, y=y - 1, pressed=pressed)


def _unmodified_key_code(body: bytes) -> int | None:
    """The key code of `CSI key ; modifiers <final>` (key defaults to 1), None when modified or malformed.

    The modifier field is 1 + a bit mask; the lock bits do not count as modifiers.
    """
    numbers = _numbers(body)
    if numbers is None:
        return None
    key, modifiers = (*numbers, 1, 1)[:2]
    return key if (modifiers - 1) & ~_LOCK_BITS == 0 else None


def _numbers(body: bytes) -> list[int] | None:
    """`;`-separated decimal fields, each cut at its first `:` sub-field; None if any is not a number."""
    if not body:
        return []
    fields = [field.split(b":")[0] for field in body.split(b";")]
    if not all(field.isdigit() for field in fields):
        return None
    return [int(field) for field in fields]
