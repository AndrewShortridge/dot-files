#!/usr/bin/env bash
# link.sh: symlink the omp strict-checking layers into omp's agent directory.
#
#   omp/lsp.json         -> <agent>/lsp.json          (layers 1-2; not tracked: gen-lsp.py
#                                                      writes this machine's first)
#   omp/hooks/*/*.{ts,js} -> <agent>/hooks/<pre|post>/ (layer 3, format hook)
#   omp/rules/*.md       -> <agent>/rules/            (layer 4 TTSR rules, layer 6 on-demand rules)
#   omp/RULES.md         -> <agent>/RULES.md          (layer 5, standing rules)
#
# <agent> is $PI_CODING_AGENT_DIR (the variable omp itself reads), else ~/.omp/agent.
# Idempotent: correct links are left alone, links pointing elsewhere are replaced,
# links into this directory whose source is gone are removed. A real file in the
# way is never overwritten: the script names it and exits 1.
#
#   ./omp/link.sh           # install / update the links
#   ./omp/link.sh --check   # list the state of every link, change nothing; exit 1 unless all ok
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
dst="${PI_CODING_AGENT_DIR:-$HOME/.omp/agent}"
check=false
case "${1:-}" in
  "") ;;
  --check) check=true ;;
  *)
    echo "usage: $0 [--check]" >&2
    exit 2
    ;;
esac

status=0
# Every source -> target pair, in a fixed order.
pairs=("$here/lsp.json" "$dst/lsp.json" "$here/RULES.md" "$dst/RULES.md")
for src in "$here"/rules/*.md; do
  [[ -e $src ]] && pairs+=("$src" "$dst/rules/$(basename "$src")")
done
for src in "$here"/hooks/{pre,post}/*.{ts,js}; do
  [[ -e $src ]] && pairs+=("$src" "$dst/hooks/$(basename "$(dirname "$src")")/$(basename "$src")")
done

link() {
  local src=$1 target=$2
  if [[ ! -e $src ]]; then
    echo "missing source  $src (not generated yet?)"
    status=1
  elif [[ -L $target ]]; then
    local current
    current="$(readlink "$target")"
    if [[ $current == "$src" ]]; then
      echo "ok              $target"
    elif $check; then
      echo "wrong link      $target -> $current (want $src)"
      status=1
    else
      ln -sfn "$src" "$target"
      echo "relinked        $target (was -> $current)"
    fi
  elif [[ -e $target ]]; then
    echo "BLOCKED         $target is a real file; move it aside (mv '$target' '$target.bak') or merge it into $src, then rerun"
    status=1
  elif $check; then
    echo "not linked      $target"
    status=1
  else
    mkdir -p "$(dirname "$target")"
    ln -s "$src" "$target"
    echo "linked          $target -> $src"
  fi
}

for ((i = 0; i < ${#pairs[@]}; i += 2)); do
  link "${pairs[i]}" "${pairs[i + 1]}"
done

# Links this script made whose source was deleted or renamed.
for target in "$dst"/rules/* "$dst"/hooks/{pre,post}/*; do
  [[ -L $target && ! -e $target ]] || continue
  stale_src="$(readlink "$target")"
  [[ $stale_src == "$here"/* ]] || continue
  if $check; then
    echo "stale link      $target -> $stale_src"
    status=1
  else
    rm "$target"
    echo "removed stale   $target"
  fi
done

exit "$status"
