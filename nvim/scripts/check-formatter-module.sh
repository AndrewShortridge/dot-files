#!/usr/bin/env bash
# lua_ls diagnostics for one module of lua/andrew/jsonl/ of ONE checkout.
#
# json_formatter (the default) uses the Lua standard library only, so it is
# checked by itself, in a scratch directory holding nothing else and with no
# settings: `vim` is then an undefined global, which pins that the module never
# touches it, and no other file's diagnostics get in the way.
#
# transcript_format calls Neovim's JSON decoder, so it is checked with the Lua
# settings read from ~/.config/helix/languages.toml (Neovim's runtime as a
# library), together with tests/spec_helper.lua, the fixtures file
# tests/jsonl_transcript_format_fixtures.lua and its specs
# tests/jsonl_transcript_format_spec.lua and
# tests/jsonl_transcript_format_contributions_spec.lua, which are held to the
# stricter bar of test files: the `no-unknown` check is on. lua_ls is pointed
# at the scratch directory, never at one file: given one file it reports no
# problem at all.
#
# Prints lua-language-server's verdict and every problem it finds; "no problems
# found" is the expected result. Exits with its status: 1 when it finds one.
#
# usage: scripts/check-formatter-module.sh [checkout dir] [module]
#        checkout dir: default the checkout this script is in
#        module: json_formatter (default) or transcript_format
set -u -o pipefail
checkout=$(realpath "${1:-$(dirname "${BASH_SOURCE[0]}")/..}")
module=${2:-json_formatter}
luals="$HOME/.local/share/nvim/mason/bin/lua-language-server"

# Copies one file of the checkout into the same place under $workspace.
copy_into_workspace() {
  if [[ ! -f "$checkout/$1" ]]; then
    echo "check-formatter-module: no $1 in $checkout" >&2
    exit 2
  fi
  mkdir -p "$workspace/${1%/*}" && cp "$checkout/$1" "$workspace/$1"
}

scratch=$(mktemp -d /tmp/formatter-module-luals.XXXXXX) || exit 2
trap 'rm -rf "$scratch"' EXIT
workspace="$scratch/module"
settings=()
case "$module" in
  json_formatter)
    copy_into_workspace lua/andrew/jsonl/json_formatter.lua
    ;;
  transcript_format)
    copy_into_workspace lua/andrew/jsonl/transcript_format.lua
    copy_into_workspace tests/spec_helper.lua
    copy_into_workspace tests/jsonl_transcript_format_fixtures.lua
    copy_into_workspace tests/jsonl_transcript_format_spec.lua
    copy_into_workspace tests/jsonl_transcript_format_contributions_spec.lua
    # The test files' bar on top of Helix's settings, never a copy of them.
    python3 -c '
import json, pathlib, sys, tomllib
lua = tomllib.loads(pathlib.Path(sys.argv[1]).read_text())["language-server"]["lua-language-server"]["config"]["Lua"]
lua["diagnostics"]["neededFileStatus"] = {"no-unknown": "Any"}
print(json.dumps(lua))
' "$HOME/.config/helix/languages.toml" >"$scratch/settings.json" || exit 2
    settings=(--configpath="$scratch/settings.json")
    ;;
  *)
    echo "check-formatter-module: no module $module (json_formatter or transcript_format)" >&2
    exit 2
    ;;
esac
cd "$scratch" || exit 2
status=0
timeout 180 "$luals" --check="$workspace" --checklevel=Hint --logpath="$scratch/log" "${settings[@]}" >"$scratch/output" 2>&1 || status=$?
# Its progress bar is redrawn with carriage returns: only the rest is printed.
tr '\r' '\n' <"$scratch/output" | awk '!/^ *$/ && !/^ *>/ && !/^Initializing/'
if ((status == 124)); then
  echo "check-formatter-module: lua-language-server took over 180 s" >&2
fi
exit "$status"
