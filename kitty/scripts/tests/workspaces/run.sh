#!/usr/bin/env bash
# Workspace tests (scripts/kitty_workspaces). Stdlib unittest; also
# collectable with `pytest scripts/tests/workspaces`.
#
# Run: `bash scripts/tests/workspaces/run.sh` (unit tests only).
# Live: `WORKSPACES_LIVE=1 bash scripts/tests/workspaces/run.sh` also runs the
# test_live_*.py tests, which start private kitty instances (their OS windows
# show for a moment and may take keyboard focus); they need Wayland.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$here/../..${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
