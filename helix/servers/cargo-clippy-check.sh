#!/usr/bin/env bash
# cargo clippy for rust-analyzer's check-on-save, with clippy::pedantic as the
# user-level default that a package's own clippy lint levels replace.
#
# One file, two roles:
#   no arguments  rust-analyzer's check.overrideCommand, run in a Cargo
#                 workspace root: `cargo clippy --workspace` with this script
#                 as RUSTC_WRAPPER; prints Cargo's JSON messages.
#   arguments     Cargo's RUSTC_WRAPPER, once per rustc invocation:
#                 `<this> clippy-driver rustc ARGS` for a workspace member,
#                 `<this> rustc ARGS` for a dependency (passed through).
#
# The choice is per package and comes from Cargo itself: it turns the
# package's [lints] table (its own, or [workspace.lints] through
# `lints.workspace = true`) into rustc arguments such as
# `--allow=clippy::ptr_arg`. A member whose arguments set no clippy level gets
# `-W clippy::pedantic`; a member with levels keeps exactly its own. Not
# `cargo clippy -- -W clippy::pedantic`: that adds the group to every member,
# after the [lints] arguments, and the last one wins (a project's
# `doc_markdown = "allow"` came back as a warning, measured).
#
# `--no-deps` changes nothing about what is linted (clippy-driver is Cargo's
# RUSTC_WORKSPACE_WRAPPER, so it runs for workspace members only) but sets
# cargo-clippy's CLIPPY_ARGS, which clippy-driver records in every crate's
# dep-info. That keeps this check's build cache apart from a plain `cargo
# clippy`'s: without it, each replayed the other's cached diagnostics,
# pedantic or not (measured).
# A RUSTC_WRAPPER from the environment (sccache) still runs around rustc; one
# set only in a .cargo/config.toml is replaced for this check.
# The other cargo arguments are the ones rust-analyzer's own check command uses
# with this config (cargo.allTargets = false, default features).
set -euo pipefail

readonly CARGO=/home/andrew/.cargo/bin/cargo

if (($# == 0)); then
  export CARGO_CLIPPY_CHECK_NEXT_WRAPPER=${RUSTC_WRAPPER:-}
  RUSTC_WRAPPER=$(realpath "${BASH_SOURCE[0]}")
  export RUSTC_WRAPPER
  exec "${CARGO}" clippy --workspace --no-deps --message-format=json-diagnostic-rendered-ansi --keep-going
fi

args=("$@")
if [[ ${1##*/} == clippy-driver ]]; then
  own_levels=false
  for arg in "${@:2}"; do
    if [[ ${arg} == clippy::* || ${arg} == --*=clippy::* || ${arg} == -[AWDF]clippy::* ]]; then
      own_levels=true
      break
    fi
  done
  if [[ ${own_levels} == false ]]; then
    args+=(-W clippy::pedantic)
  fi
fi
exec ${CARGO_CLIPPY_CHECK_NEXT_WRAPPER:+"${CARGO_CLIPPY_CHECK_NEXT_WRAPPER}"} "${args[@]}"
