#!/usr/bin/env bash
# Run a command line written with ~/ for the home directory.
#
# settings.json names no home directory, so one file serves every machine. Zed
# expands a leading ~/ in a language server's binary.path and nowhere else:
# binary.arguments reach the server as written. A server whose arguments name
# files under the home directory has this script as its binary.path and its
# own command line as the arguments; each word that starts with ~/ gets $HOME
# there, and the command replaces this process.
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
