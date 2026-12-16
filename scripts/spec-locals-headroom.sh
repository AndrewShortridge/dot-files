#!/usr/bin/env bash
# How many more file-level locals the JSON formatter spec
# (tests/jsonl_json_formatter_spec.lua) of ONE checkout can take.
#
# Lua allows 200 local variables per function, and the spec's main chunk is
# one function, so every file-level `local` in it (helper, constant, fixture)
# uses one up. Past the limit the spec stops compiling. Prints one number: the
# locals that can still be added before that.
#
# usage: scripts/spec-locals-headroom.sh [checkout dir]
#        (default: the checkout this script is in)
set -u
checkout=$(realpath "${1:-$(dirname "${BASH_SOURCE[0]}")/..}")
spec="$checkout/tests/jsonl_json_formatter_spec.lua"
if [ ! -f "$spec" ]; then
  echo "spec-locals-headroom: no tests/jsonl_json_formatter_spec.lua in $checkout" >&2
  exit 2
fi
script=$(mktemp /tmp/spec-locals-headroom.XXXXXX.lua)
cat >"$script" <<'LUA'
local path = arg[1]
local handle = assert(io.open(path, "r"))
local source = handle:read("*a")
handle:close()
-- Extra locals go before the spec's last statement, `_H.finish()`.
local head, tail = source:match("^(.*)\n(_H%.finish%(%)%s*)$")
if not head then
  head, tail = source, ""
end
local headroom = -1
for extra = 0, 200 do
  local additions = {}
  for index = 1, extra do
    additions[index] = ("local headroom_probe_%d = %d"):format(index, index)
  end
  local chunk = loadstring(head .. "\n" .. table.concat(additions, "\n") .. "\n" .. tail, "spec")
  if not chunk then
    break
  end
  headroom = extra
end
io.stdout:write(tostring(headroom), "\n")
LUA
nvim --headless -u NONE -l "$script" "$spec"
rm -f "$script"
