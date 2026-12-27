"""The program the live float tests float (stub_float_kitten.py): asks for box sizes on keys, logs what it sees.

  float_stub.py LOG

Logs `area <AREA_ENV value>` and `size <columns> <lines>` at start and on every
resize. Keys: `1` asks for 30x8, `2` for 50x12, `3` for more than any tab
holds, `q` quits (which closes the overlay).
"""

from __future__ import annotations

import os
import signal
import sys
import tty
from pathlib import Path
from types import FrameType
from typing import Final, TextIO

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kitty_float.protocol import AREA_ENV, BoxSize, request

SIZES: Final = {"1": BoxSize(30, 8), "2": BoxSize(50, 12), "3": BoxSize(999, 999)}
QUIT: Final = "q"


def main(log_path: str) -> None:
    with open(log_path, "a", buffering=1) as log:
        log.write(f"area {os.environ.get(AREA_ENV, '')}\n")
        _log_size(log)

        def on_resize(_signal: int, _frame: FrameType | None) -> None:
            _log_size(log)

        signal.signal(signal.SIGWINCH, on_resize)
        tty.setcbreak(sys.stdin.fileno())
        while (key := os.read(sys.stdin.fileno(), 1).decode()) != QUIT:
            if (size := SIZES.get(key)) is not None:
                sys.stdout.write(f"{request(size)}\x1b[H\x1b[2Jbox {key}")
                sys.stdout.flush()


def _log_size(log: TextIO) -> None:
    columns, lines = os.get_terminal_size()
    log.write(f"size {columns} {lines}\n")


if __name__ == "__main__":
    main(sys.argv[1])
