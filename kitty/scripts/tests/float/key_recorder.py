"""Pane program for the live Leader chord tests: records every byte its terminal sends it.

  python3 key_recorder.py OUT

It puts its terminal in raw mode, then creates OUT (so the test knows it is reading) and appends each byte it reads
to OUT as it arrives, until its terminal closes.
"""

from __future__ import annotations

import os
import sys
import tty


def main(out_path: str) -> None:
    tty.setraw(sys.stdin.fileno())
    with open(out_path, "ab", buffering=0) as out:
        while data := os.read(sys.stdin.fileno(), 1024):  # until its terminal closes: the read fails or reads nothing
            out.write(data)


if __name__ == "__main__":
    main(sys.argv[1])
