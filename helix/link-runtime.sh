#!/usr/bin/env bash
# Link Helix runtime with query overrides.
# Builds ~/.config/helix/runtime from the fork's runtime: every entry is a symlink
# into the fork, except the query files in ~/.config/helix/query-overrides/, which
# take their place. Each overridden language also gets `queries/fork-<lang>`, a link
# to the fork's own queries, so an override can start with `; inherits: fork-<lang>`.
# A language the fork has no queries for (fortran-fixed, defined in languages.toml)
# is linked from its override folder alone.
# Every hx binary and `hx --grammar build` see the fork's runtime as before.
# Run: ~/.config/helix/link-runtime.sh (again after the fork gains a language or runtime folder)
set -euo pipefail

fork=/home/andrew/Desktop/Personal-Projects/Helix-Editor-Minimax/helix/runtime
conf=$HOME/.config/helix
overrides=$conf/query-overrides
target=$conf/runtime

new=$(mktemp -d "$conf/.runtime.XXXXXX")
trap 'rm -rf "$new"' ERR

for entry in "$fork"/*; do
  [[ $(basename "$entry") == queries ]] || ln -s "$entry" "$new/"
done

mkdir "$new/queries"
for lang_dir in "$fork"/queries/*/; do
  lang_dir=${lang_dir%/}
  lang=$(basename "$lang_dir")
  if [[ ! -d $overrides/$lang ]]; then
    ln -s "$lang_dir" "$new/queries/"
    continue
  fi
  mkdir "$new/queries/$lang"
  for file in "$lang_dir"/*; do
    [[ -e $overrides/$lang/$(basename "$file") ]] || ln -s "$file" "$new/queries/$lang/"
  done
  ln -s "$overrides/$lang"/* "$new/queries/$lang/"
  ln -s "$lang_dir" "$new/queries/fork-$lang"
done

for lang_dir in "$overrides"/*/; do
  lang_dir=${lang_dir%/}
  [[ -e $new/queries/$(basename "$lang_dir") ]] || ln -s "$lang_dir" "$new/queries/"
done

# The old runtime is either the original symlink or a tree this script built (dirs
# and symlinks only); anything else is somebody's files, so stop.
if [[ -L $target ]]; then
  rm "$target"
elif [[ -d $target ]]; then
  if [[ -n $(find "$target" -type f -print -quit) ]]; then
    echo "link-runtime: $target holds real files; move them, then rerun" >&2
    rm -rf "$new"
    exit 1
  fi
  rm -r "$target"
fi
mv "$new" "$target"
chmod 755 "$target"
echo "link-runtime: $target linked to $fork with overrides for: $(ls "$overrides" | tr '\n' ' ')"
