#!/usr/bin/env bash
# lua_ls diagnostics for the JSON formatter module
# (lua/andrew/jsonl/json_formatter.lua) of ONE checkout.
#
# The module uses the Lua standard library only, so it is checked by itself, in
# a scratch directory holding nothing else: no Neovim runtime is needed and no
# other file's diagnostics get in the way. Prints lua-language-server's verdict;
# "no problems found" is the expected result.
#
# usage: scripts/check-formatter-module.sh [checkout dir]
#        (default: the checkout this script is in)
set -u
checkout=$(realpath "${1:-$(dirname "${BASH_SOURCE[0]}")/..}")
module="$checkout/lua/andrew/jsonl/json_formatter.lua"
if [ ! -f "$module" ]; then
  echo "check-formatter-module: no lua/andrew/jsonl/json_formatter.lua in $checkout" >&2
  exit 2
fi
scratch=$(mktemp -d /tmp/formatter-module-luals.XXXXXX)
mkdir "$scratch/module" && cp "$module" "$scratch/module/"
cd "$scratch" || exit 2
timeout 180 lua-language-server --check "$scratch/module" --checklevel=Hint --logpath="$scratch/log" 2>&1 | tr -s ' \n' | tail -n 3
if [ -f "$scratch/log/check.json" ]; then
  cat "$scratch/log/check.json"
fi
rm -rf "$scratch"
