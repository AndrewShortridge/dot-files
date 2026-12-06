"""A pane program for the live float tests: counts the resizes (SIGWINCH) it gets into a file.

winch_counter.py COUNT_FILE
"""

from __future__ import annotations

import signal
import sys
from pathlib import Path
from types import FrameType


def main(count_file: Path) -> None:
    count = 0

    def on_resize(_signal: int, _frame: FrameType | None) -> None:
        nonlocal count
        count += 1
        count_file.write_text(str(count))

    signal.signal(signal.SIGWINCH, on_resize)
    count_file.write_text(str(count))
    print(f"counting resizes into {count_file}", flush=True)
    while True:
        signal.pause()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
