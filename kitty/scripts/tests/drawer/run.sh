#!/usr/bin/env bash
# Drawer tests (scripts/kitty_drawer, scripts/drawer.py). Stdlib unittest; also
# collectable with `pytest scripts/tests/drawer`.
#
# Run: `bash scripts/tests/drawer/run.sh` (unit tests only).
# Live: `DRAWER_LIVE=1 bash scripts/tests/drawer/run.sh` also runs test_live.py,
# which shows real Drawer panels in private Drawer groups on a private tmux
# server (they take keyboard focus for a moment); it needs Wayland.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$here/../..${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
