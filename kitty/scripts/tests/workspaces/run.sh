#!/usr/bin/env bash
# Workspace tests (scripts/kitty_workspaces). Stdlib unittest; also
# collectable with `pytest scripts/tests/workspaces`.
#
# Run: `bash scripts/tests/workspaces/run.sh` (unit tests only).
# Live: `WORKSPACES_LIVE=1 bash scripts/tests/workspaces/run.sh` also runs the
# test_live_*.py tests, which start private kitty instances (their OS windows
# show for a moment and may take keyboard focus); they need Wayland. The
# Leader chord's live tests share scripts/tests/float/which_key_live.py,
# which imports the Pickers' live support (scripts/tests/picker/picker_live.py).
# omp: `OMP_LIVE=1` runs test_live_omp_turns.py, which runs real omp turns
# (real model calls on the user's omp login, so apart from WORKSPACES_LIVE);
# it needs omp on PATH and Wayland.
# Claude Code: `CLAUDE_LIVE=1` runs test_live_claude_turns.py and the real-turn
# tests of test_live_claude_notifications.py (WORKSPACES_LIVE runs its other
# tests), which start the user's Claude Code TUI and run real Claude turns
# (real model calls on the user's Claude login, and Claude writes its own
# bookkeeping under ~/.claude); they need claude on PATH and Wayland.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$here/../..:$here/../float:$here/../drawer:$here/../picker${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
