#!/usr/bin/env bash
# Run yazi for the <space>e / <space>E bindings in config.toml and leave the
# picked paths, one per line, in the chooser file those bindings open next.
#
# Helix runs this through :insert-output, the one shell command that blocks
# (:sh runs in the background, so its steps would race the :open after it), and
# pastes whatever it prints into the current buffer, so it prints nothing. On
# failure it exits with yazi's status and an empty stderr, which Helix reports
# as "Shell command failed: status N" instead of inserting anything. Delete it
# once Helix runs interactive commands itself (helix-editor/helix#15059).
set -uo pipefail

chooser="${HOME}/.cache/helix/yazi-chooser"
start="${1:-.}"
# A scratch buffer's name, [scratch], is no path: open the working directory.
[[ -e "${start}" ]] || start=.

rm -f "${chooser}"
status=0
# Stderr is dropped because Helix would paste it: yazi warns there of a terminal
# response timeout when Helix's input reader takes the reply to its query.
yazi "${start}" --chooser-file="${chooser}" 2>/dev/null || status=$?
# Yazi leaves the alternate screen on exit; put Helix's back, with bracketed
# paste.
printf '\033[?1049h\033[?2004h' >/dev/tty
# Nothing picked: name the chooser file itself, so goto_file stays on it and the
# close that follows returns to the starting buffer. Left empty, goto_file
# would open its directory.
[[ -s "${chooser}" ]] || printf '%s\n' "${chooser}" >"${chooser}"
exit "${status}"
