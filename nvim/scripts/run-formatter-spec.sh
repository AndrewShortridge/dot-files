#!/usr/bin/env bash
# Runs the JSON formatter spec (tests/jsonl_json_formatter_spec.lua) of ONE
# checkout: the one this script is in, another git worktree of the config, or
# a scratch copy with the same layout.
#
# The spec finds the formatter through stdpath("config"). In ~/.config/nvim a
# plain `nvim --headless -u NONE -l tests/jsonl_json_formatter_spec.lua` is
# right; in any other checkout it loads the module of ~/.config/nvim and
# reports on that one, whatever the checkout holds. This points
# stdpath("config") at the checkout, and keeps Neovim's state, cache and data
# out of $HOME.
#
# A scratch copy needs only lua/andrew/jsonl/json_formatter.lua,
# tests/spec_helper.lua and tests/jsonl_json_formatter_spec.lua, which makes
# it the way to see a case fail against a deliberately broken module.
#
# usage: scripts/run-formatter-spec.sh [checkout dir]
#        (default: the checkout this script is in)
set -u
checkout=$(realpath "${1:-$(dirname "${BASH_SOURCE[0]}")/..}")
if [ ! -f "$checkout/tests/jsonl_json_formatter_spec.lua" ]; then
  echo "run-formatter-spec: no tests/jsonl_json_formatter_spec.lua in $checkout" >&2
  exit 2
fi
XDG_CONFIG_HOME=$(dirname "$checkout")
NVIM_APPNAME=$(basename "$checkout")
XDG_STATE_HOME=/tmp/nvim-formatter-spec-xdg/state
XDG_CACHE_HOME=/tmp/nvim-formatter-spec-xdg/cache
XDG_DATA_HOME=/tmp/nvim-formatter-spec-xdg/data
export XDG_CONFIG_HOME NVIM_APPNAME XDG_STATE_HOME XDG_CACHE_HOME XDG_DATA_HOME
echo "run-formatter-spec: stdpath(\"config\") = $XDG_CONFIG_HOME/$NVIM_APPNAME" >&2
cd "$checkout" && exec nvim --headless -u NONE -l tests/jsonl_json_formatter_spec.lua
