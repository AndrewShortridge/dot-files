#!/usr/bin/env bash
# kitty remote-control client tests (scripts/kitty_remote). Stdlib unittest;
# also collectable with `pytest scripts/tests/remote`.
#
# Run: `bash scripts/tests/remote/run.sh`.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PYTHONPATH="$here/../..${PYTHONPATH:+:$PYTHONPATH}"
python3 -m unittest discover -s "$here" -p 'test_*.py' -v
