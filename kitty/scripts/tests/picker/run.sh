#!/usr/bin/env bash
# Picker tests (scripts/pickers, scripts/picker_kitten.py): the protocol contract with
# crates/picker, the Command palette's, the Workspace picker's, the Window picker's, the Tab picker's, the Agent
# picker's and the Session picker's Picker sources (the ssh host enumeration against the fixtures in scripts/tests/ssh_hosts), and
# the launcher over the float host's fakes (scripts/tests/float/float_fakes.py). The live tests
# reuse the Workspace suite's live support (scripts/tests/workspaces). Stdlib unittest.
#
# Run: `bash scripts/tests/picker/run.sh`. The Rust half of the contract runs with `cargo test`.
# Live: `PICKER_LIVE=1 bash scripts/tests/picker/run.sh`; the Workspace picker's Leader chord tests run this
# checkout's release build of kitty-which-key, which this runner builds first when live (a failed build fails the run).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${PICKER_LIVE:-}" == 1 ]]; then
  cargo build --release --locked -p kitty_picker --bin kitty-which-key --manifest-path "$here/../../../Cargo.toml"
fi
export PYTHONPATH="$here/../..:$here/../float:$here/../drawer:$here/../workspaces${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
