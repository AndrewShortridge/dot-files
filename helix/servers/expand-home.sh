#!/usr/bin/env bash
# Run a command line written with ~/ for the home directory.
#
# languages.toml and Zed's settings.json name no home directory, so one file
# serves every machine, and neither Helix nor Zed expands ~ or $HOME in a
# server's arguments. A command line whose arguments name files under the home
# directory is given to this script: each word that starts with ~/ gets $HOME
# there, and the command replaces this process. Helix reaches the script
# through /bin/sh, as it expands nothing in `command` either
# (../resolve-languages.py lists its forms); Zed names it ~/ in binary.path,
# which Zed does expand.
#
# usage: expand-home.sh <command> [argument...]
set -euo pipefail

if (($# == 0)); then
  echo "usage: ${0##*/} <command> [argument...]" >&2
  exit 2
fi

words=()
for word in "$@"; do
  if [[ $word == [~]/* ]]; then
    word=$HOME/${word:2}
  fi
  words+=("$word")
done
exec "${words[@]}"
