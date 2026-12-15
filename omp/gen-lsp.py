#!/usr/bin/env python3
"""gen-lsp.py -- generate omp's LSP config (lsp.json) from Helix's languages.toml.

lsp.json is written per machine and not tracked: omp expands neither ~ nor
$HOME in a command, and tells rust-analyzer by its command's file name, which
a /bin/sh wrapper would hide. So it holds this machine's absolute paths.

~/.config/helix/languages.toml is the one source of truth for language servers.
This script turns it into the user-level LSP config of the omp coding agent
(omp://lsp-config.md), so the agent checks its edits with exactly the servers
and settings the editor runs:

  * languages.toml is read the way Helix reads it: the user file merged over
    Helix's built-in languages.toml (helix-loader's merge_toml_values, depth 3).
    The built-in file is read out of the hx binary it is compiled into, so
    what omp runs follows the Helix this machine runs.
    The user file names no home directory; it is read through
    helix/resolve-languages.py, which gives this machine's absolute commands
    and paths for the forms Helix needs.
    Every language of the user file that sets `language-servers` contributes
    all its servers; every other language contributes those of its servers the
    user file defines (gjs/gts run typescript-language-server, PKGBUILD
    bash-language-server, as in Helix).
  * command / args       -> command / args (commands must be absolute paths;
                            `environment` becomes an /usr/bin/env prefix)
  * file-types           -> fileTypes, in omp's form: `.ext` for an extension,
                            a file name, or the file name of a `*Name` glob.
                            omp compares a fileType with a file's last extension
                            and its whole name, so other globs (`dir/*`,
                            `BUILD.*`, `*.app.src`) have no omp form. `{a,b}`
                            alternatives are expanded.
  * roots                -> nothing omp can use. omp roots every server at its
                            session cwd (rootUri, the one workspace folder; a
                            file in another git checkout adds that checkout's
                            .git directory as a folder). rootMarkers only decide
                            which servers serve a file: those with a marker in
                            the cwd, else once a marker turns up between the
                            file's directory and the cwd. ["."] exists in every
                            directory, so a server serves every file it handles
                            from the first edit on, as Helix starts it for every
                            such file. A narrower marker (the roots, `*.rs`)
                            leaves the first write of a file in a new directory
                            unchecked (omp resolves servers before writing), and
                            would still not root the server at the project.
                            `required-root-patterns` replaces ["."]: the server
                            starts only where one of them matches.
  * config               -> initOptions (Helix sends it as initializationOptions)
                            and settings: Helix answers workspace/configuration
                            by walking a dotted section into `config`; omp looks
                            the section up as one key, so every table of
                            `config` is emitted under its dotted path ("" = all).
  * language-id / name   -> languageId. Helix sends its language's id with each
                            file, omp one id per server entry and otherwise
                            infers one from the extension ("plaintext" for
                            Fortran, `.es6`, `.pyw`...). A server whose
                            languages share one id gets it. Otherwise the file
                            types whose id omp infers right share one entry
                            without an id, and each other id gets an entry of
                            its own: "fortls" (fortran) and
                            "fortls@fortran-fixed" (fortran_fixed), each its own
                            process, as omp keys clients on languageId.
  * the first server of a language is its primary; every other one is
    `isLinter: true` (omp asks primaries first for single-answer requests).
  * omp's built-in servers run only where Helix runs the same program: for each
    built-in file type, Helix's language for that file must list a server with
    the built-in's command, and no generated entry may serve it. Otherwise the
    built-in gets `disabled: true`, or the `fileTypes` that remain. A
    `language-servers = []` therefore switches omp's built-ins off for that
    language. The built-ins are read from the installed omp binary, so an omp
    upgrade that adds one makes lsp.json stale.

Run:
  python3 ~/dot-files/dot-files/omp/gen-lsp.py           # rewrite lsp.json
  python3 ~/dot-files/dot-files/omp/gen-lsp.py --check   # exit 1 if stale
Test: cd ~/dot-files/dot-files/omp && python3 -m unittest test_gen_lsp
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import mmap
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, NamedTuple

HOME = Path.home()
HERE = Path(__file__).resolve().parent
USER_LANGUAGES = HOME / ".config/helix/languages.toml"
RESOLVER = HERE.parent / "helix/resolve-languages.py"
# The hx and omp this machine runs: the first on PATH, else where dot-files
# and omp's installer put them. Helix's built-in languages.toml and omp's
# built-in servers are read out of them.
BUILTIN_LANGUAGES = Path(shutil.which("hx") or HOME / ".config/helix/bin/hx")
OMP_BINARY = Path(shutil.which("omp") or HOME / ".bun/bin/omp")
OUTPUT = HERE / "lsp.json"

# hx holds its built-in languages.toml as written (helix-loader's
# include_bytes!), from this first line of the file on. No length or
# terminator marks its end: the text of the next constant follows directly.
HELIX_LANGUAGES_START = b"# Language support configuration"
# Every top-level key of Helix's languages.toml.
HELIX_LANGUAGES_KEYS = frozenset(
  {"use-grammars", "language-server", "language", "grammar"}
)
TOML_ERROR_LINE = re.compile(r"\(at line (\d+), column \d+\)")

# Helix merges the user file over its built-in one at this depth
# (helix-loader/src/config.rs).
HELIX_MERGE_DEPTH = 3
# Root marker that exists in every directory: omp tests markers with
# fs.existsSync(path.join(dir, marker)).
ANY_DIRECTORY = "."
GENERATED_NOTE = (
  "GENERATED by gen-lsp.py from ~/.config/helix/languages.toml; edit that file "
  "and rerun the script, never this one."
)
# Tables the bundled omp binary holds as JS object literals (Bun output, one
# key per line): its built-in servers, and the extension -> [highlight id,
# LSP language id] table it infers a document's languageId from.
OMP_DEFAULTS_MARKER = b"// packages/coding-agent/src/lsp/defaults.json\n"
OMP_LANGUAGES_MARKER = b"// packages/coding-agent/src/utils/lang-from-path.ts\n"
OMP_TABLE_END = b"\n};\n"
JS_BARE_KEY = re.compile(r"^(\s*)([A-Za-z_$][\w$]*):", re.MULTILINE)
# Name of the extra entry for a languageId omp cannot infer.
SPLIT_SEPARATOR = "@"


class ConfigError(Exception):
  """languages.toml holds something omp cannot express."""


class FileType(NamedTuple):
  """A Helix file type in omp's terms."""

  omp: str  # the fileType: `.ext` for an extension, else a file name
  example: str  # a file name it matches, to infer omp's languageId from


def merge_toml_values(left: object, right: object, depth: int) -> object:
  """helix_loader::merge_toml_values: right wins; arrays of tables merge by `name`."""
  if isinstance(left, list) and isinstance(right, list):
    if depth == 0:
      return right
    items = list(left)
    for rvalue in right:
      name = rvalue.get("name") if isinstance(rvalue, dict) else None
      pos = next(
        (
          i
          for i, v in enumerate(items)
          if name is not None and isinstance(v, dict) and v.get("name") == name
        ),
        None,
      )
      items.append(
        rvalue if pos is None else merge_toml_values(items.pop(pos), rvalue, depth - 1)
      )
    return items
  if isinstance(left, dict) and isinstance(right, dict):
    return merge_toml_tables(left, right, depth)
  return right


def merge_toml_tables(
  left: dict[Any, Any], right: dict[Any, Any], depth: int
) -> dict[Any, Any]:
  """merge_toml_values of two tables."""
  if depth == 0:
    return right
  merged = dict(left)
  for key, rvalue in right.items():
    merged[key] = (
      merge_toml_values(merged.pop(key), rvalue, depth - 1) if key in merged else rvalue
    )
  return merged


def leading_toml(text: str) -> dict[str, Any]:
  """The TOML document `text` starts with: its lines before the first one that
  is not TOML."""
  try:
    return tomllib.loads(text)
  except tomllib.TOMLDecodeError as error:
    line = TOML_ERROR_LINE.search(str(error))
    if line is None:
      raise
    return tomllib.loads("\n".join(text.split("\n")[: int(line[1]) - 1]))


def builtin_languages(path: Path) -> dict[str, Any]:
  """Helix's built-in languages.toml, from `path`: that file, or an hx binary.

  In hx the document ends where the bytes after it stop being TOML. Bytes that
  go on as TOML would be read too; they would bring other top-level tables,
  which is refused.
  """
  with (
    path.open("rb") as handle,
    mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data,
  ):
    start = data.find(HELIX_LANGUAGES_START)
    if start < 0:
      raise ConfigError(
        f"{path}: Helix's built-in languages.toml not found (no line"
        f" {HELIX_LANGUAGES_START.decode()!r})"
      )
    end = data.find(b"\0", start)
    embedded = end >= 0
    text = data[start : end if embedded else len(data)].decode(errors="replace")
  try:
    languages = leading_toml(text) if embedded else tomllib.loads(text)
  except tomllib.TOMLDecodeError as error:
    raise ConfigError(f"{path}: built-in languages.toml: {error}") from error
  unknown = sorted(languages.keys() - HELIX_LANGUAGES_KEYS)
  if unknown:
    raise ConfigError(
      f"{path}: built-in languages.toml has top-level {unknown}: not Helix's"
      " languages.toml, or text read past its end"
    )
  return languages


def omp_tables(binary: Path) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
  """The installed omp's built-in servers and its extension -> LSP language id table."""

  def table(data: mmap.mmap, marker: bytes) -> dict[str, Any]:
    start = data.find(marker)
    if start < 0:
      raise ConfigError(
        f"{binary}: {marker.decode().strip()} not found (omp bundle layout changed)"
      )
    body_start = data.find(b"= {", start) + 2
    literal = data[body_start : data.find(OMP_TABLE_END, body_start) + 2].decode()
    return json.loads(JS_BARE_KEY.sub(r'\1"\2":', literal))

  with (
    binary.open("rb") as handle,
    mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as data,
  ):
    servers, languages = (
      table(data, OMP_DEFAULTS_MARKER),
      table(data, OMP_LANGUAGES_MARKER),
    )
  return servers, {extension: ids[1] for extension, ids in languages.items()}


def omp_language_id(file_name: str, extension_ids: dict[str, str]) -> str:
  """The languageId omp sends for a file when its server sets none (detectLanguageId)."""
  base = file_name.lower()
  if base in ("dockerfile", "containerfile") or base.startswith("dockerfile."):
    return "dockerfile"
  special = {
    ".emacs": "emacs-lisp",
    "makefile": "makefile",
    "gnumakefile": "makefile",
    "justfile": "just",
  }
  if base in special:
    return special[base]
  dot = base.rfind(".")
  extension = base[dot + 1 :] if dot > 0 else ""
  if base == "cmakelists.txt" or extension == "cmake":
    return "cmake"
  return extension_ids.get(extension, "plaintext")


def expand_braces(glob: str) -> list[str]:
  """globset's `{a,b}` alternatives as separate globs (not nested)."""
  start = glob.find("{")
  end = glob.find("}", start)
  if start < 0 or end < 0:
    return [glob]
  head, tail = glob[:start], glob[end + 1 :]
  return [
    out
    for alternative in glob[start + 1 : end].split(",")
    for out in expand_braces(head + alternative + tail)
  ]


def rust_extension(file_name: str) -> str | None:
  """std::path::Path::extension of a file name: none for `.bashrc` or `Makefile`."""
  stem, dot, extension = file_name.rpartition(".")
  return extension if dot and stem else None


def file_types(language: dict[str, Any]) -> list[FileType]:
  """The language's Helix file-types that omp can express.

  Helix matches an extension string against Path::extension and a glob against
  the absolute path, `*/` prepended (so a plain glob is a file name and `*Name`
  any path ending in Name, `*` crossing `/`). omp matches a fileType against
  the file's last extension and its whole name, case-insensitively, so `*Name`
  becomes Name and a glob for an extension holding a dot (`.hpp.in`) has no
  omp form.
  """
  out = []
  for entry in language.get("file-types", []):
    if isinstance(entry, str):
      # An extension never holds a dot: Helix would never match one that does.
      if "." not in entry:
        out.append(FileType(f".{entry}", f"file.{entry}"))
      continue
    for glob in expand_braces(entry["glob"]):
      suffix = glob.removeprefix("*")
      if not suffix or any(char in glob for char in "/?[") or "*" in suffix:
        continue
      if suffix == glob:
        out.append(FileType(glob, glob))
      elif not suffix.startswith("."):
        out.append(FileType(suffix, suffix))
      elif "." not in suffix[1:]:
        out.append(FileType(suffix, f"file{suffix}"))
  return out


def normalize_type(file_type: str) -> str:
  """omp matches fileTypes case-insensitively, with or without the leading dot."""
  return file_type.lower().removeprefix(".")


def toml_string(value: object, where: str) -> str:
  """A string languages.toml must hold at `where`."""
  if not isinstance(value, str):
    raise ConfigError(f"{where} must be a string, not {value!r}")
  return value


def server_name(entry: str | dict[str, Any]) -> str:
  """A `language-servers` item: a name, or a table with `name` and feature filters."""
  return (
    entry
    if isinstance(entry, str)
    else toml_string(entry.get("name"), "language-servers name")
  )


def config_sections(config: dict[str, Any]) -> dict[str, Any]:
  """Every answer Helix gives to workspace/configuration, keyed by section."""
  sections: dict[str, Any] = {"": config} if config else {}

  def walk(prefix: str, table: dict[str, Any]) -> None:
    for key, value in table.items():
      if isinstance(value, dict):
        sections[prefix + key] = value
        walk(f"{prefix}{key}.", value)

  walk("", config)
  return sections


def server_command(name: str, server: dict[str, Any]) -> tuple[str, list[str]]:
  command = toml_string(server.get("command"), f"[language-server.{name}] command")
  args: list[str] = list(server.get("args", []))
  if not Path(command).is_absolute():
    raise ConfigError(
      f"[language-server.{name}] command {command!r} is not an absolute path; pin it in languages.toml"
    )
  environment = server.get("environment")
  if environment:
    return "/usr/bin/env", [f"{key}={value}" for key, value in environment.items()] + [
      command,
      *args,
    ]
  return command, args


def helix_language_id(language: dict[str, Any]) -> str:
  """The languageId Helix sends: `language-id`, else the language name."""
  return toml_string(language.get("language-id", language["name"]), "language-id")


def helix_language(
  file_name: str, languages: list[dict[str, Any]]
) -> dict[str, Any] | None:
  """The language Helix gives a file of this name (Loader::language_for_filename).

  The longest matching glob wins (the last of equals), else the last language
  listing the file's extension.
  """
  path = f"/{file_name}"
  found, found_length = None, -1
  for language in languages:
    for entry in language.get("file-types", []):
      if not isinstance(entry, dict):
        continue
      glob = (
        entry["glob"] if entry["glob"].startswith(("/", "*/")) else f"*/{entry['glob']}"
      )
      if len(glob) >= found_length and any(
        fnmatch.fnmatchcase(path, g) for g in expand_braces(glob)
      ):
        found, found_length = language, len(glob)
  if found is not None:
    return found
  extension = rust_extension(file_name)
  return next(
    (
      language
      for language in reversed(languages)
      if extension in language.get("file-types", [])
    ),
    None,
  )


def helix_runs(
  command: str,
  file_type: str,
  languages: list[dict[str, Any]],
  definitions: dict[str, Any],
) -> bool:
  """Whether Helix runs a server with this program for omp fileType `file_type`."""
  language = helix_language(
    f"file{file_type}" if file_type.startswith(".") else file_type, languages
  )
  return language is not None and any(
    Path(definitions.get(server_name(entry), {}).get("command", "")).name == command
    for entry in language.get("language-servers", [])
  )


def language_groups(
  name: str, languages: list[dict[str, Any]], extension_ids: dict[str, str]
) -> list[tuple[str, list[FileType], str | None]]:
  """A server's file types as omp entries: (entry name, file types, languageId).

  A file type belongs to the first language listing it. One id for all
  languages: one entry carrying it. Otherwise the file types whose id omp
  infers from the file share an entry without one, and every other id gets an
  entry of its own (`server@language`, a second process).
  """
  claimed: set[str] = set()
  typed: list[tuple[FileType, str, str]] = []  # file type, Helix id, language name
  for language in languages:
    for file_type in file_types(language):
      if file_type.omp.lower() not in claimed:
        claimed.add(file_type.omp.lower())
        typed.append((file_type, helix_language_id(language), language["name"]))
  ids = {helix_language_id(language) for language in languages}
  if len(ids) == 1:
    return [(name, [file_type for file_type, _, _ in typed], ids.pop())]

  shared: list[FileType] = []
  explicit: dict[str, tuple[str, list[FileType]]] = {}
  for file_type, language_id, language_name in typed:
    if omp_language_id(file_type.example, extension_ids) == language_id:
      shared.append(file_type)
    else:
      explicit.setdefault(language_id, (language_name, []))[1].append(file_type)
  groups: list[tuple[str, list[FileType], str | None]] = (
    [(name, shared, None)] if shared else []
  )
  for language_id, (language_name, members) in explicit.items():
    groups.append(
      (
        f"{name}{SPLIT_SEPARATOR}{language_name}" if groups else name,
        members,
        language_id,
      )
    )
  return groups


def user_languages(path: Path) -> dict[str, Any]:
  """The user languages.toml with its home-directory forms resolved."""
  command = [sys.executable, str(RESOLVER), str(path)]
  result = subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True)
  return json.loads(result.stdout)


def generate(user_path: Path, builtin_path: Path, omp_binary: Path) -> dict[str, Any]:
  user = user_languages(user_path)
  merged = merge_toml_tables(builtin_languages(builtin_path), user, HELIX_MERGE_DEPTH)
  languages: list[dict[str, Any]] = merged.get("language", [])
  by_name = {language["name"]: language for language in languages}
  definitions = merged.get("language-server", {})
  user_servers = user.get("language-server", {})
  builtins, extension_ids = omp_tables(omp_binary)

  # Server name -> the languages using it: the user file's own server lists
  # first, in its order, then the user's servers in the other languages.
  configured = [
    by_name[language["name"]]
    for language in user.get("language", [])
    if "language-servers" in language
  ]
  configured_names = {language["name"] for language in configured}
  users: dict[str, list[tuple[dict[str, Any], int]]] = {}
  for language in configured:
    for position, entry in enumerate(language["language-servers"]):
      if server_name(entry) not in definitions:
        raise ConfigError(
          f"language {language['name']!r} uses undefined server {server_name(entry)!r}"
        )
      users.setdefault(server_name(entry), []).append((language, position))
  for language in languages:
    if language["name"] in configured_names:
      continue
    for position, entry in enumerate(language.get("language-servers", [])):
      if server_name(entry) in user_servers:
        users.setdefault(server_name(entry), []).append((language, position))

  servers: dict[str, dict[str, Any]] = {}
  for name, used_by in users.items():
    server = definitions[name]
    command, args = server_command(name, server)
    langs = [language for language, _ in used_by]
    markers = server.get("required-root-patterns") or [ANY_DIRECTORY]
    config = server.get("config", {})
    for entry_name, types, language_id in language_groups(name, langs, extension_ids):
      entry: dict[str, Any] = {
        "command": command,
        "args": args,
        "fileTypes": [file_type.omp for file_type in types],
        "rootMarkers": markers,
      }
      if language_id is not None:
        entry["languageId"] = language_id
      entry["initOptions"] = config
      entry["settings"] = config_sections(config)
      entry["isLinter"] = all(position > 0 for _, position in used_by)
      servers[entry_name] = entry

  covered = {
    normalize_type(t) for entry in servers.values() for t in entry["fileTypes"]
  }
  for name, builtin in builtins.items():
    if name in servers:
      continue
    program = Path(builtin["command"]).name
    remaining = [
      t
      for t in builtin["fileTypes"]
      if normalize_type(t) not in covered
      and helix_runs(program, t, languages, definitions)
    ]
    if not remaining:
      servers[name] = {"disabled": True}
    elif len(remaining) < len(builtin["fileTypes"]):
      servers[name] = {"fileTypes": remaining}

  return {"_comment": GENERATED_NOTE, "servers": servers}


def render(config: dict[str, Any]) -> str:
  return json.dumps(config, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
  parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
  parser.add_argument(
    "--languages", type=Path, default=USER_LANGUAGES, help="user languages.toml"
  )
  parser.add_argument(
    "--builtin",
    type=Path,
    default=BUILTIN_LANGUAGES,
    help="hx binary holding Helix's built-in languages.toml, or that file",
  )
  parser.add_argument(
    "--omp",
    type=Path,
    default=OMP_BINARY,
    help="omp binary holding the built-in servers",
  )
  parser.add_argument("--output", type=Path, default=OUTPUT)
  parser.add_argument(
    "--check", action="store_true", help="exit 1 if --output is stale; write nothing"
  )
  options = parser.parse_args()
  try:
    text = render(generate(options.languages, options.builtin, options.omp))
  except ConfigError as error:
    print(f"gen-lsp: {error}", file=sys.stderr)
    return 2
  if options.check:
    current = options.output.read_text() if options.output.exists() else ""
    if current != text:
      print(
        f"gen-lsp: {options.output} is stale; run {Path(__file__).name}",
        file=sys.stderr,
      )
      return 1
    return 0
  options.output.write_text(text)
  print(f"gen-lsp: wrote {options.output} ({len(text.splitlines())} lines)")
  return 0


if __name__ == "__main__":
  sys.exit(main())
