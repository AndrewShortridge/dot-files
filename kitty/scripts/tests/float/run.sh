#!/usr/bin/env bash
# Float tests (scripts/kitty_float, scripts/which_key_float.py, the which-key popup as a float).
# Stdlib unittest; also collectable with `pytest scripts/tests/float`.
#
# Run: `bash scripts/tests/float/run.sh` (unit tests only).
# Live: `WHICH_KEY_LIVE=1 bash scripts/tests/float/run.sh` also runs test_live_float.py (a stub
# floated over tabs of counting panes, and a fast which-key chord) and test_live_which_key_popup.py
# (the popup's box and a failing chord), each in a private kitty (an OS window shows on screen for
# a moment); they need Wayland.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$here/../..${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
