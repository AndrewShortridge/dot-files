#!/usr/bin/env -S /bin/sh -c 'exec "$HOME/miniconda3/bin/python3" "$0" "$@"'
"""rustfmt for an editor buffer: stdin -> stdout, configured as for FILE.

  rustfmt-stdin.py FILE < buffer > formatted

Helix's `:format` (languages.toml), nvim's conform and omp's format hook run
it with the buffer's absolute path. It runs rustfmt the way rust-analyzer
does (Helix formatted Rust through it before): from the file's directory, so
rustfmt finds the project's rustfmt.toml / .rustfmt.toml (else
~/.config/rustfmt/rustfmt.toml) and the project's rust-toolchain, with the
crate's edition from Cargo.toml. rustfmt alone defaults to edition 2015 on
stdin and rejects 2018+ syntax.

Edition: the nearest Cargo.toml with a [package]: its `edition`, through
`edition.workspace = true` the workspace root's [workspace.package] edition,
Cargo's 2015 when it sets none. A file in no package gets 2024, the newest
edition, as rust-analyzer gives a file outside any crate.
"""

import os
import sys
import tomllib
from typing import Any

RUSTFMT = os.path.expanduser("~/.cargo/bin/rustfmt")
DETACHED_EDITION = "2024"


def manifests(directory: str) -> list[dict[str, Any]]:
  """Every Cargo.toml from `directory` up to the root, parsed, nearest first."""
  found = []
  while True:
    candidate = os.path.join(directory, "Cargo.toml")
    if os.path.isfile(candidate):
      with open(candidate, "rb") as handle:
        found.append(tomllib.load(handle))
    parent = os.path.dirname(directory)
    if parent == directory:
      return found
    directory = parent


def edition(directory: str) -> str:
  found = manifests(directory)
  for index, manifest in enumerate(found):
    package = manifest.get("package")
    if package is None:
      continue
    value = package.get("edition", "2015")
    if not (isinstance(value, dict) and value.get("workspace")):
      return str(value)
    # The workspace root: this manifest or the nearest one above with [workspace].
    for root in found[index:]:
      if "workspace" in root:
        return str(root["workspace"].get("package", {}).get("edition", "2015"))
    return "2015"
  return DETACHED_EDITION


def main(argv: list[str]) -> int:
  if len(argv) != 2 or argv[1].startswith("-"):
    sys.stderr.write(f"usage: {os.path.basename(argv[0])} FILE < buffer\n")
    return 2
  directory = os.path.dirname(os.path.abspath(argv[1]))
  edition_of_file = edition(directory)
  # rustfmt.toml is searched from the working directory up; a buffer whose
  # directory does not exist yet runs from the nearest existing one.
  while not os.path.isdir(directory):
    directory = os.path.dirname(directory)
  os.chdir(directory)
  os.execv(RUSTFMT, [RUSTFMT, "--emit", "stdout", "--edition", edition_of_file])


if __name__ == "__main__":
  sys.exit(main(sys.argv))
