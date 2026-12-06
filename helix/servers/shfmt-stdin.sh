#!/usr/bin/env bash
# shfmt for an editor buffer: stdin -> stdout, configured as for FILE.
#
#   shfmt-stdin.sh FILE < buffer > formatted
#
# Helix's `:format` (languages.toml), nvim's conform and omp's format hook run
# it with the buffer's absolute path.
#
# The house style is `-i 2 -ci -bn`: 2-space indent, indented case patterns,
# && and | may start a line (measured on the user's 245 scripts: the fewest
# changed lines; -s, -sr and -fn each added more). shfmt reads a project's
# .editorconfig only when it gets no formatting flags, so the flags are left
# out when an .editorconfig between FILE and its EditorConfig root sets a shfmt
# key: shfmt then formats exactly as the project's own `shfmt` run does
# (indent included). The trigger is the one bash-language-server uses.
set -euo pipefail

shfmt=/home/andrew/.local/share/nvim/mason/bin/shfmt
if [[ $# -ne 1 || $1 != /* ]]; then
  echo "usage: ${0##*/} ABSOLUTE-FILE < buffer" >&2
  exit 2
fi
file=$1

# shfmt's EditorConfig keys (man shfmt), without indent_style/indent_size:
# those describe every file type, not this formatter.
keys='shell_variant|binary_next_line|switch_case_indent|space_redirects|keep_padding|function_next_line|never_split|simplify|minify'
dir=${file%/*}
while :; do
  config=${dir:-/}/.editorconfig
  if [[ -f $config ]]; then
    if grep -qiE "^[[:space:]]*($keys)[[:space:]]*=" "$config"; then
      exec "$shfmt" --filename "$file"
    fi
    grep -qiE '^[[:space:]]*root[[:space:]]*=[[:space:]]*true' "$config" && break
  fi
  [[ -z $dir ]] && break
  dir=${dir%/*}
done
exec "$shfmt" -i 2 -ci -bn --filename "$file"
