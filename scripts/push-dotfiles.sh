#!/usr/bin/env bash
# Publish this config's `development` branch to the dot-files repo, under nvim/.
#
# Run as `git push-dotfiles` (alias: !scripts/push-dotfiles.sh). The dot-files
# clone is the URL of the `dot-files` remote, a local path; its push URL is
# no_push so a plain `git push dot-files` cannot put this tree at that repo's
# root.
#
# Each run builds one squash commit: its tree is `development`'s tree without
# the paths dot-files does not carry (.scratch/), its parent the previous squash
# commit, its `nvim-commit:` trailer the commit it holds. That commit is merged
# into dot-files `development` with -Xsubtree=nvim, `development` into `main`,
# and both are pushed. Squashing keeps this repo's own history, and with it
# every .scratch/ ever committed, out of the public repo; chaining the squash
# commits gives every merge a real base, so an edit made under nvim/ in
# dot-files is merged with, not overwritten by, the next sync.
#
# The merges run in a temporary worktree of the clone, at the clone's
# origin/development and origin/main; the clone's checkout is not touched
# except to fast-forward its local `development` and `main` afterwards.
#
# Exits 1 without pushing when the merge into `development` conflicts, and
# with `development` pushed when only the merge into `main` conflicts.
set -euo pipefail

readonly source_branch=development
readonly prefix=nvim
readonly trailer=nvim-commit
readonly excluded=(.scratch)

die() {
  printf 'push-dotfiles: %s\n' "$*" >&2
  exit 1
}

# Prints the latest squash commit reachable from HEAD of the worktree $1: the
# merge into development repeats the trailer, so merges are skipped.
last_squash() {
  local work=$1 last
  last=$(git -C "${work}" log -1 --no-merges --format=%H --grep="^${trailer}: " HEAD)
  [[ -n ${last} ]] || die "no '${trailer}:' trailer in dot-files history: nothing to merge onto"
  printf '%s\n' "${last}"
}

# Prints a squash commit of $4 onto the squash commit $2 (which holds $3), built
# in worktree $1 with the scratch index $5.
build_squash() {
  local work=$1 last=$2 last_source=$3 source=$4 index=$5
  local tree log count summary
  git -C "${work}" merge-base --is-ancestor "${last_source}" "${source}" \
    || die "last synced commit ${last_source} is not in ${source_branch}'s history"

  GIT_INDEX_FILE=${index} git -C "${work}" read-tree "${source}"
  GIT_INDEX_FILE=${index} git -C "${work}" rm --cached -r -q --ignore-unmatch -- "${excluded[@]}"
  tree=$(GIT_INDEX_FILE=${index} git -C "${work}" write-tree)

  log=$(git -C "${work}" log --reverse --format='- %s' "${last_source}..${source}")
  count=$(git -C "${work}" rev-list --count "${last_source}..${source}")
  summary=$(git -C "${work}" log -1 --format=%s "${source}")
  ((count == 1)) || summary="${summary} (+$((count - 1)) more)"

  git -C "${work}" commit-tree "${tree}" -p "${last}" \
    -m "${summary}" -m "${log}" -m "${trailer}: ${source}"
}

# Merges $2 into the detached worktree $1 with subject $3 and pushes it to the
# dot-files branch $4; extra arguments (body -m, -X) go to `git merge` after it.
merge_and_push() {
  local work=$1 commit=$2 message=$3 branch=$4
  shift 4
  if ! git -C "${work}" merge --quiet --no-ff -m "${message}" "$@" "${commit}"; then
    printf 'conflicts:\n' >&2
    git -C "${work}" diff --name-only --diff-filter=U >&2
    git -C "${work}" merge --abort
    die "merging into ${branch} conflicts; ${branch} not pushed"
  fi
  git -C "${work}" push --quiet origin "HEAD:refs/heads/${branch}"
}

# Fast-forwards the clone $1's local development and main to origin.
update_clone() {
  local clone=$1 current branch
  current=$(git -C "${clone}" branch --show-current)
  for branch in development main; do
    if [[ ${branch} == "${current}" ]]; then
      git -C "${clone}" merge --quiet --ff-only "origin/${branch}" \
        || printf 'push-dotfiles: %s in %s left behind origin/%s\n' "${branch}" "${clone}" "${branch}" >&2
    else
      git -C "${clone}" fetch --quiet . "origin/${branch}:${branch}" \
        || printf 'push-dotfiles: %s in %s left behind origin/%s\n' "${branch}" "${clone}" "${branch}" >&2
    fi
  done
}

main() {
  local repo clone tmp work source last last_source squash subject body dev merged
  repo=$(git rev-parse --show-toplevel)
  clone=$(git -C "${repo}" remote get-url dot-files) \
    || die "no 'dot-files' remote: git remote add dot-files <path of the dot-files clone>"
  [[ -d ${clone} ]] || die "the dot-files remote '${clone}' is not a local clone"
  source=$(git -C "${repo}" rev-parse "refs/heads/${source_branch}")

  tmp=$(mktemp -d)
  work=${tmp}/worktree
  # shellcheck disable=SC2064 # expand now: the paths are fixed for this run
  trap "git -C '${clone}' worktree remove --force '${work}' 2>/dev/null; rm -rf '${tmp}'" EXIT

  git -C "${clone}" fetch --quiet origin
  git -C "${clone}" worktree add --quiet --detach "${work}" origin/development
  git -C "${work}" fetch --quiet --no-tags "${repo}" "refs/heads/${source_branch}"

  last=$(last_squash "${work}")
  last_source=$(git -C "${work}" log -1 --format="%(trailers:key=${trailer},valueonly)" "${last}")
  if [[ ${last_source} == "${source}" ]]; then
    printf 'dot-files already holds %s\n' "${source:0:10}"
    return 0
  fi
  squash=$(build_squash "${work}" "${last}" "${last_source}" "${source}" "${tmp}/index")
  if git -C "${work}" diff-tree --quiet "${last}" "${squash}"; then
    printf 'nothing to publish: commits since the last sync touch only %s\n' "${excluded[*]}"
    return 0
  fi

  subject=$(git -C "${work}" log -1 --format=%s "${squash}")
  body=$(git -C "${work}" log -1 --format=%b "${squash}")
  merge_and_push "${work}" "${squash}" "nvim: ${subject}" development -m "${body}" -Xsubtree="${prefix}"
  dev=$(git -C "${work}" rev-parse HEAD)
  git -C "${work}" checkout --quiet --detach origin/main
  merge_and_push "${work}" "${dev}" "Merge development: nvim: ${subject}" main
  merged=$(git -C "${work}" rev-parse HEAD)

  git -C "${clone}" fetch --quiet origin
  update_clone "${clone}"
  printf 'published %s to dot-files: development %s, main %s\n' \
    "${source:0:10}" "${dev:0:10}" "${merged:0:10}"
}

main "$@"
