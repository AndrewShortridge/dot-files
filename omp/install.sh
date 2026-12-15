#!/usr/bin/env bash
# omp (oh-my-pi) user config: agent/ here mirrors the config half of ~/.omp/agent
# (config.yml: model roles, per-agent model overrides, theme, status line, LSP,
# task and TTSR settings; skills/). agent/config.yml is a copy of the live
# ~/.omp/agent/config.yml: `pull` refreshes it, so `apply` never drops a key set
# live. `apply` also writes this machine's lsp.json with gen-lsp.py (it is not
# tracked: it holds absolute paths) and runs link.sh, which links the
# strict-checking layers (lsp.json, RULES.md, rules/, hooks/; see README.md)
# into ~/.omp/agent.
#
#   ./omp/install.sh          # new machine: install omp if missing, then apply
#   ./omp/install.sh apply    # copy agent/ into ~/.omp/agent
#   ./omp/install.sh pull     # copy the live config back here, then commit
#
# Not tracked, per machine: logins (stored in ~/.omp/agent/agent.db), sessions,
# history, caches, downloaded tools. After apply, run `omp` and `/login` for
# anthropic (OAuth) and minimax-code (API key).
# The terminal-browser skill is linked into ~/.agents/skills by terminal-browser's
# own installer, not from here.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
src="$here/agent"
dst="$HOME/.omp/agent"

apply() {
  install -d -m 700 "$dst"
  if [[ -f "$dst/config.yml" ]] && ! cmp -s "$src/config.yml" "$dst/config.yml"; then
    local stamp
    stamp="$(date +%Y%m%d%H%M%S)"
    cp "$dst/config.yml" "$dst/config.yml.bak-$stamp"
  fi
  install -m 600 "$src/config.yml" "$dst/config.yml"
  mkdir -p "$dst/skills"
  cp -r "$src/skills/." "$dst/skills/"
  echo "omp: config and skills applied to $dst; log in with /login inside omp"
  python3 "$here/gen-lsp.py"
  "$here/link.sh"
}

case "${1:-install}" in
  install)
    if ! command -v omp >/dev/null; then
      curl -fsSL https://omp.sh/install | sh
    fi
    apply
    ;;
  apply)
    apply
    ;;
  pull)
    install -m 644 "$dst/config.yml" "$src/config.yml"
    rm -rf "$src/skills"
    cp -r "$dst/skills" "$src/skills"
    echo "omp: live config copied to $src"
    ;;
  *)
    echo "usage: $0 [install|apply|pull]" >&2
    exit 2
    ;;
esac
