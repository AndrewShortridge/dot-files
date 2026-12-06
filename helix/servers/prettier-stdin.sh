#!/usr/bin/env bash
# prettier for an editor buffer: stdin -> stdout, configured as for FILE.
#
#   prettier-stdin.sh FILE < buffer > formatted
#
# Helix's `:format` (languages.toml), nvim's conform and omp's format hook run
# it with the buffer's absolute path. prettier resolves its config
# (.prettierrc, `overrides` by path) from the file's path, but reads
# .prettierignore and .gitignore from its working directory only. It runs here
# from the project root, as `prettier --write .` does: the nearest directory
# above FILE with a .prettierignore or a .git, else FILE's own directory (the
# nearest existing one, for a file whose directory does not exist yet). An
# ignored file is printed back unchanged.
set -euo pipefail

prettier=/home/andrew/miniconda3/bin/prettier
if [[ $# -ne 1 || $1 != /* ]]; then
  echo "usage: ${0##*/} ABSOLUTE-FILE < buffer" >&2
  exit 2
fi
file=$1

root=
nearest=
dir=${file%/*}
while :; do
  if [[ -f ${dir:-/}/.prettierignore || -e ${dir:-/}/.git ]]; then
    root=${dir:-/}
    break
  fi
  [[ -z $nearest && -d ${dir:-/} ]] && nearest=${dir:-/}
  [[ -z $dir ]] && break
  dir=${dir%/*}
done
cd "${root:-$nearest}"
exec "$prettier" --stdin-filepath "$file"
