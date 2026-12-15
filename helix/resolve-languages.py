#!/usr/bin/env python3
"""languages.toml with this machine's home directory written out.

languages.toml names no home directory, so one file serves every machine, and
Helix expands neither ~ nor $HOME anywhere in it. A path under the home
directory is therefore in one of these forms, each expanded by what reads it:

  command = "/bin/sh"
  args = ["-c", 'exec "$HOME/PROGRAM" "$@"', "NAME", ARGUMENT...]
      A server or formatter whose arguments name nothing under the home
      directory. sh expands $HOME; NAME is sh's $0.
  args = ["-c", 'exec "$HOME/.config/helix/servers/expand-home.sh" "$@"',
          "expand-home.sh", "~/PROGRAM", ARGUMENT...]
      One whose arguments do. servers/expand-home.sh puts $HOME for the ~/
      that starts a word of the command line after it.
  args = ["-c", 'PATH="$HOME/DIR:$PATH" exec "$HOME/PROGRAM" "$@"', ...]
      A server that runs a program named in its config and expands nothing in
      that name (bash-language-server's shellcheckPath). The config holds the
      program's file name, which the server finds in DIR.
  "~/PATH" in a server's config
      Where that server expands it (fortran-compiler's compilers,
      lua-language-server's library).
  ["/bin/sh", "-c", 'exec "$HOME/PROGRAM" "$@"', "NAME"] in a server's config
      Where the server runs a command line (rust-analyzer's
      check.overrideCommand).

Helix runs these as written. The other readers of languages.toml compare or
copy its commands (omp/gen-lsp.py, zed/scripts/check-lsp-mirror.py,
nvim/tests/lsp_server_config_spec.lua) and need what the forms stand for:
resolve() replaces each with the absolute command line, path or program it
runs on this machine. A file name in the config of a server started with
PATH="$HOME/DIR:$PATH" is resolved only while DIR holds that program.

Prints the resolved file as JSON. Exit status: 0, or 2 when the file cannot
be read.

usage: resolve-languages.py [FILE]   (default: languages.toml beside this script)
"""

import json
import os
import re
import sys
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, NamedTuple, TypeIs

SH: Final = "/bin/sh"
LAUNCHER: Final = ".config/helix/servers/expand-home.sh"
# Group 1: the directory put first on PATH, if any. Group 2: the program. Both
# are relative to the home directory.
SH_EXEC: Final = re.compile(
  r'(?:PATH="\$HOME/([^":]+):\$PATH" )?exec "\$HOME/([^"]+)" "\$@"'
)
WRAPPER_WORDS: Final = 4  # SH, "-c", the script, sh's $0


class CommandLine(NamedTuple):
  words: list[str]  # the program and its arguments, absolute
  path_dir: str | None  # the directory the wrapper puts first on PATH


def is_table(value: object) -> TypeIs[Mapping[str, object]]:
  return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def is_strings(value: object) -> TypeIs[Sequence[str]]:
  return isinstance(value, list) and all(isinstance(item, str) for item in value)


def expand(word: str, home: str) -> str:
  return f"{home}/{word.removeprefix('~/')}" if word.startswith("~/") else word


def unwrap(words: Sequence[str], home: str) -> CommandLine | None:
  """The command line `words` runs through SH; None when they are not a
  wrapper of the forms above."""
  if len(words) < WRAPPER_WORDS or words[0] != SH or words[1] != "-c":
    return None
  script = SH_EXEC.fullmatch(words[2])
  if script is None:
    return None
  directory, program = script.group(1, 2)
  path_dir = f"{home}/{directory}" if isinstance(directory, str) else None
  rest = list(words[WRAPPER_WORDS:])
  if program != LAUNCHER:
    return CommandLine([f"{home}/{program}", *rest], path_dir)
  if not rest:
    return None
  return CommandLine([expand(word, home) for word in rest], path_dir)


def resolve_string(value: str, home: str, path_dir: str | None) -> str:
  if path_dir is not None and "/" not in value:
    program = f"{path_dir}/{value}"
    if os.path.isfile(program) and os.access(program, os.X_OK):
      return program
  return expand(value, home)


def resolve_config(value: object, home: str, path_dir: str | None) -> object:
  """A server's config, or a part of it, with every form resolved."""
  if isinstance(value, str):
    return resolve_string(value, home, path_dir)
  if is_strings(value):
    line = unwrap(value, home)
    if line is not None:
      return line.words
  if isinstance(value, list):
    return [resolve_config(item, home, path_dir) for item in value]
  if is_table(value):
    return {key: resolve_config(item, home, path_dir) for key, item in value.items()}
  return value


def resolve_command(table: object, home: str) -> tuple[object, str | None]:
  """A server's or formatter's table with `command` and `args` as the command
  line it runs, and the directory its wrapper puts first on PATH."""
  if not is_table(table):
    return table, None
  command, args = table.get("command"), table.get("args", [])
  if not isinstance(command, str) or not is_strings(args):
    return table, None
  line = unwrap([command, *args], home)
  if line is None:
    return table, None
  resolved = {**table, "command": line.words[0], "args": line.words[1:]}
  return resolved, line.path_dir


def resolve_server(server: object, home: str) -> object:
  table, path_dir = resolve_command(server, home)
  if is_table(table) and "config" in table:
    return {**table, "config": resolve_config(table["config"], home, path_dir)}
  return table


def resolve_language(language: object, home: str) -> object:
  if is_table(language) and "formatter" in language:
    formatter, _ = resolve_command(language["formatter"], home)
    return {**language, "formatter": formatter}
  return language


def resolve(languages: Mapping[str, object], home: str) -> dict[str, object]:
  """`languages` (a parsed languages.toml) with every form resolved for `home`."""
  resolved = dict(languages)
  servers = languages.get("language-server")
  if is_table(servers):
    resolved["language-server"] = {
      name: resolve_server(server, home) for name, server in servers.items()
    }
  entries = languages.get("language")
  if isinstance(entries, list):
    resolved["language"] = [resolve_language(entry, home) for entry in entries]
  return resolved


def main() -> int:
  default = Path(__file__).resolve().with_name("languages.toml")
  path = Path(sys.argv[1]) if len(sys.argv) > 1 else default
  try:
    with path.open("rb") as file:
      languages = tomllib.load(file)
  except (OSError, tomllib.TOMLDecodeError) as error:
    print(f"{path}: {error}", file=sys.stderr)
    return 2
  json.dump(resolve(languages, str(Path.home())), sys.stdout)
  return 0


if __name__ == "__main__":
  sys.exit(main())
