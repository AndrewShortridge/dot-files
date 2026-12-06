#!/usr/bin/env bash
# ShellCheck for bash-language-server, run from the script's own directory.
#
# bash-language-server (5.8) pipes the buffer to `shellcheck ... -` from its own
# working directory (the editor's or omp's cwd). ShellCheck looks for a
# .shellcheckrc from the working directory up when it reads stdin, so a
# project's .shellcheckrc below that directory was never read, and
# `source-path=SCRIPTDIR` meant the wrong directory. The server passes the
# script's directory as its last --source-path; this runs ShellCheck from
# there, as `shellcheck FILE` in a terminal would.
#
# bash-language-server's shellcheckPath (languages.toml, nvim's bashls) points
# here; any other argument passes through unchanged.
set -euo pipefail

dir=
for arg; do
  if [[ $arg == --source-path=* ]]; then
    dir=${arg#--source-path=}
  fi
done
# A new buffer's directory may not exist yet: lint from where we are.
if [[ -n $dir && -d $dir ]]; then
  cd -- "$dir"
fi
exec /home/andrew/.local/share/nvim/mason/bin/shellcheck "$@"
