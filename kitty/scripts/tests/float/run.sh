#!/usr/bin/env bash
# Float tests (scripts/kitty_float, the Leader chord's launcher and the Which-key popup as a float).
# Stdlib unittest; also collectable with `pytest scripts/tests/float`.
#
# Run: `bash scripts/tests/float/run.sh` (unit tests only).
# Live: `WHICH_KEY_LIVE=1 bash scripts/tests/float/run.sh` also runs test_live_float.py (a stub
# floated over tabs of counting panes), test_live_demoted_float.py (the kitty internals ADR-0008
# relies on: a float demoted in one call hands its Target window back at once),
# test_live_leader_chord.py (the Leader chord's launcher
# on ctrl+space, keys handed to kitty's key dispatch, and the Which-key popup),
# test_live_which_key_text.py (the Which-key popup aligned on wide characters and emoji) and
# test_live_which_key_emphasis.py (the Which-key popup's attributes cell for cell), each in a
# private kitty (an OS window
# shows on screen for a moment); they need Wayland. The Which-key popup's live tests run this
# checkout's release build of kitty-which-key, which this runner builds first when live (a failed
# build fails the run); run by unittest alone, they skip without a build.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${WHICH_KEY_LIVE:-}" == 1 ]]; then
  cargo build --release --locked -p kitty_picker --bin kitty-which-key --manifest-path "$here/../../../Cargo.toml"
fi
# picker/ and workspaces/: the Leader chord's live tests open the Command palette as its live tests do (picker_live).
export PYTHONPATH="$here/../..:$here/../picker:$here/../workspaces${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
