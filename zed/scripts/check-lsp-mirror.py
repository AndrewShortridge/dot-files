#!/usr/bin/env python3
"""Check that Zed runs Helix's servers and formatters and paints Fortran as nvim.

~/.config/helix/languages.toml is the single source of truth for servers,
formatters and their flags; Neovim and Zed copy it by hand. Neovim's copy is
checked by ~/.config/nvim/tests/lsp_server_config_spec.lua, Zed's by this
script: settings.json (`lsp`, `languages`) and the custom extension's
lsp-extension/extension.toml (the languages each of its servers serves).

Home directory: neither file names one, so each serves every machine.
languages.toml is read through Helix's resolve-languages.py, which gives this
machine's absolute paths for the forms Helix needs. Each of those paths under
the home directory must be in Zed in the form its reader expands (the Home
directory tables below).

File types: every file name a languages.toml `file-types` entry stands for must
open in Zed as the mapped language, and no file name a mapped Zed language
claims (its path_suffixes, settings.json `file_types`) may open in Helix as a
language mapped elsewhere or unmapped. Helix's built-in file-types, which
languages.toml does not repeat, are not compared: a file name only they claim
is skipped.

Fortran colouring, which nvim defines and Zed copies:
- lsp-extension/languages/fortran/highlights.scm must be nvim-treesitter's
  Fortran highlights followed by nvim's `;; extends` additions, pattern by
  pattern (comments and layout aside), after QUERY_TOKEN_RULES,
  QUERY_REGEX_PREFIXES and QUERY_DEVIATIONS.
- settings.json `global_lsp_settings.semantic_token_rules` must have one rule
  per token type of fortran-extras' legend (lsp_semantic_tokens.lua), whose
  style is the Zed style of the nvim group its highlight.lua group links to
  (M.LINKS, NVIM_GROUP_STYLES), after only refinements of it.
- In each theme of themes/ and each installed theme `theme` selects, with
  settings.json's theme_overrides: every capture of that query resolves to a
  syntax key (one the port renamed to, `attribute.fortran`, by its own name),
  and each token rule's style list resolves first to its nvim group's style
  or a refinement of it.
- In each theme with an nvim counterpart (NVIM_THEMES: Soft Paper's from
  themes/soft-paper.lua, One Dark Pro's from the `highlights` of
  plugins/colorscheme.lua over onedarkpro's palette): a capture whose exact
  @group nvim defines (`@C.fortran` before `@C`) resolves, by Zed's lookup
  (its own key or a prefix), to a style with that group's colour, and its
  bold and italic where the group sets them. A link to a group nvim's file
  does not define (onedarkpro's own) is checked by name: the key is the
  group's or the link target's.
- `semantic_tokens` must be "combined", for Fortran too.

Prints one `path: expected X, got Y` line per difference. Exit status: 0 Zed
matches, 1 any drift, 2 an input cannot be read.

usage: check-lsp-mirror.py [--helix FILE] [--settings FILE] [--extension FILE]
                           [--installed DIR] [--nvim-treesitter-highlights FILE]
                           [--nvim-highlights FILE] [--zed-highlights FILE]
                           [--semantic-tokens FILE] [--nvim-highlight-lua FILE]
                           [--themes DIR] [--nvim-soft-paper FILE]
                           [--nvim-colorscheme FILE] [--onedarkpro-palette FILE]
"""

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Final, Literal, NamedTuple, TypeIs

ZED_DIR: Final = Path(__file__).resolve().parent.parent
# Beside Zed's directory in ~/.config and in the dot-files checkout alike.
HELIX_RESOLVER: Final = ZED_DIR.parent / "helix" / "resolve-languages.py"

# --- The Contract between languages.toml and the Zed config -----------------
# The server ids and language names settings.json and lsp-extension/ were
# written to. Change them here and there together.

# Helix server -> its key under settings.json `lsp` (Zed's server id).
SERVER_KEYS: Final[dict[str, str]] = {
  "fortls": "fortls",
  "fortran-extras": "fortran-extras",
  "fortitude": "fortitude",
  "fortran-compiler": "fortran-compiler",
  "typescript-language-server": "typescript-language-server",
  "vscode-eslint-language-server": "eslint",  # Zed's built-in ESLint adapter
  "rust-analyzer": "rust-analyzer",
  "ty": "ty",
  "ruff": "ruff",
  "basedpyright": "basedpyright",
  "clangd": "clangd",
  "bash-language-server": "bash-language-server",
  "lua-language-server": "lua-language-server",
  "luacheck": "luacheck",
}

# Helix language -> Zed language. Zed has no JSX language: JavaScript holds .jsx.
# Zsh is the custom extension's, so zsh files leave Zed's Shell Script and its
# bash-language-server, as Helix's zsh leaves bash.
LANGUAGES: Final[dict[str, str]] = {
  "fortran": "Fortran",
  "fortran-fixed": "Fortran Fixed",
  "typescript": "TypeScript",
  "tsx": "TSX",
  "javascript": "JavaScript",
  "jsx": "JavaScript",
  "rust": "Rust",
  "python": "Python",
  "c": "C",
  "cpp": "C++",
  "bash": "Shell Script",
  "zsh": "Zsh",
  "lua": "Lua",
}

# languages.toml languages Helix 25.07.1 has no built-in definition of, so an
# absent `language-servers` means none rather than Helix's default list.
HELIX_ADDED_LANGUAGES: Final = frozenset({"fortran-fixed", "zsh", "shell-config"})

# Servers the custom extension (lsp-extension/extension.toml) registers.
EXTENSION_SERVERS: Final = frozenset(
  {
    "fortls",
    "fortran-extras",
    "fortitude",
    "fortran-compiler",
    "luacheck",
    "ctags-lsp",
    "emmet-ls",
  }
)

# nvim's servers that Helix lacks (nvim lua/andrew/plugins/lsp/lspconfig.lua):
# not compared with Helix, but their binary must be there.
NVIM_ONLY: Final = frozenset({"ctags-lsp", "emmet-ls", "prisma-language-server"})


class Deviation(NamedTuple):
  """An intended difference from Helix at one settings path."""

  reason: str
  adjust: Callable[[object], object]  # Helix's value -> the value Zed must have
  explains: tuple[str, ...] = ()  # other drift paths the difference stands for


def insert_before_separator(
  flag: str, values: tuple[str, ...]
) -> Callable[[object], object]:
  """`flag value` pairs inserted before the first "--" of an argument list."""

  def adjust(args: object) -> object:
    if not is_strings(args) or "--" not in args:
      return args
    at = args.index("--")
    return [
      *args[:at],
      *(item for value in values for item in (flag, value)),
      *args[at:],
    ]

  return adjust


def zed_only(value: object) -> Callable[[object], object]:
  """`value` where Helix has none; once Helix has one, the deviation is stale."""

  def adjust(helix: object) -> object:
    return value if isinstance(helix, Absent) else helix

  return adjust


# Intended differences from Helix, by settings path. Zed must have the
# adjusted value, so the rest of Helix's value is still checked. A deviation
# that no longer changes anything, or a drift it explains that is gone, is
# reported, so none outlives its reason.
DEVIATIONS: Final[dict[str, Deviation]] = {
  "lsp.basedpyright.binary.arguments": Deviation(
    reason=(
      "Zed 1.32 has no per-server feature restriction (Helix only-features ="
      " [diagnostics, code-action]) and merges hover, completion, signature"
      " help, goto, references and inlay hints from every capable server; the"
      " filter keeps nvim's BASEDPYRIGHT_KEPT_CAPABILITIES."
    ),
    adjust=insert_before_separator(
      "--keep-capability",
      (
        "positionEncoding",
        "textDocumentSync",
        "codeActionProvider",
        "executeCommandProvider",
        "workspace",
      ),
    ),
    explains=("languages.Python.language_servers[basedpyright]",),
  ),
  "lsp.fortran-extras.initialization_options.semanticTokens": Deviation(
    reason=(
      "Zed renders the MPI/OpenMP library colouring nvim paints with extmarks"
      " from fortran-extras' semantic tokens; Helix has no semantic tokens, and"
      " nvim must not receive the option, or it would paint twice. `settings`"
      " stays Helix's config."
    ),
    adjust=zed_only(True),
  ),
}

# --- Home directory -------------------------------------------------------------
# Zed 1.32 expands a leading ~/ in binary.path (crates/worktree
# resolve_relative_path) and nothing else: binary.arguments, a formatter's
# command (crates/project lsp_store.rs format_via_external_command) and the
# options go out as written. So, for a path under the home directory:
# - binary.path: ~/.
# - binary.arguments: HOME_LAUNCHER as binary.path, and the command line, each
#   path with ~/, as its arguments.
# - a formatter's command: SH with sh_exec()'s arguments, then Helix's.
# - an option: OPTION_FORMS or PATH_PROGRAMS, by what the server does with it.

SH: Final = "/bin/sh"
HOME_LAUNCHER: Final = "~/.config/helix/servers/expand-home.sh"
# A path that needs no quoting between the double quotes of a shell script.
SH_PLAIN: Final = re.compile(r"[\w@%+=:,./-]+")
# The script sh_exec() writes; group 1 is the program, below the home directory.
SH_EXEC: Final = re.compile(r'(?:PATH="[^"]*" )?exec "\$HOME/([^"]+)" "\$@"')


def below_home(value: object) -> str | None:
  """`value` relative to the home directory, when it is a path below it."""
  home = f"{Path.home()}/"
  if isinstance(value, str) and value.startswith(home):
    return value.removeprefix(home)
  return None


def tilde(value: object) -> object:
  """A path below the home directory as ~/...: one, or each item of a list."""
  if is_array(value):
    return [tilde(item) for item in value]
  relative = below_home(value)
  return value if relative is None else f"~/{relative}"


def sh_exec(command: object, path_dirs: Sequence[str] = ()) -> list[str] | None:
  """SH's arguments that run `command`, a program below the home directory,
  with the arguments after them and `path_dirs` (below it too) first on PATH;
  None when `command` is elsewhere or a path would need quoting."""
  relative = below_home(command)
  if relative is None or not all(
    SH_PLAIN.fullmatch(path) for path in (relative, *path_dirs)
  ):
    return None
  dirs = "".join(f"$HOME/{directory}:" for directory in path_dirs)
  path = f'PATH="{dirs}$PATH" ' if path_dirs else ""
  return ["-c", f'{path}exec "$HOME/{relative}" "$@"', Path(relative).name]


def sh_command(value: object) -> object:
  """A command line whose program is below the home directory, run by SH."""
  if is_strings(value) and value:
    arguments = sh_exec(value[0])
    if arguments is not None:
      return [SH, *arguments, *value[1:]]
  return value


def bare_name(value: object) -> object:
  """The file name of a path below the home directory."""
  relative = below_home(value)
  return value if relative is None else Path(relative).name


# Options that hold a path, by Zed's server id: the option's keys and the form
# Zed must send, which is the one that server expands.
OPTION_FORMS: Final[dict[str, dict[tuple[str, ...], Callable[[object], object]]]] = {
  # helix/servers/fortran-compiler.py probe() expands a leading ~.
  "fortran-compiler": {("compilers",): tilde},
  # lua-language-server 3.19 expands one (script/files.lua normalize).
  "lua-language-server": {("Lua", "workspace", "library"): tilde},
  # rust-analyzer runs the list as written, without a shell.
  "rust-analyzer": {("check", "overrideCommand"): sh_command},
}

# Options that name a program the server runs as written and expands nothing
# in (bash-language-server 5.8 spawns shellcheckPath): Zed sends the bare name
# and starts the server through SH with the program's directory first on PATH.
PATH_PROGRAMS: Final[dict[str, tuple[tuple[str, ...], ...]]] = {
  "bash-language-server": (("bashIde", "shellcheckPath"),),
}

# Zed 1.32's native languages and their path_suffixes, in registration order:
# Plain Text (crates/language/src/language.rs PLAIN_TEXT, added by
# LanguageRegistry::new), then crates/languages/src/lib.rs built_in_languages,
# each read from crates/grammars/src/<name>/config.toml. Extension languages
# follow, sorted by name (extension_host.rs ExtensionIndex.languages, a
# BTreeMap); one named like a native language is dropped.
ZED_NATIVE_LANGUAGES: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
  ("Plain Text", ("txt",)),
  (
    "Shell Script",
    (
      "sh",
      "bash",
      "bashrc",
      "bash_profile",
      "bash_aliases",
      "bash_login",
      "bash_logout",
      "brushrc",
      "bats",
      "envrc",
      "profile",
      "zsh",
      "zshrc",
      "zshenv",
      "zsh_profile",
      "zsh_aliases",
      "zsh_histfile",
      "zlogin",
      "zprofile",
      "PKGBUILD",
      "APKBUILD",
      "ebuild",
    ),
  ),
  ("C", ("c",)),
  (
    "C++",
    (
      "cc",
      "ccm",
      "hh",
      "cpp",
      "cppm",
      "h",
      "hpp",
      "cxx",
      "cxxm",
      "hxx",
      "c++",
      "c++m",
      "h++",
      "hip",
      "ipp",
      "inl",
      "ino",
      "ixx",
      "cu",
      "cuh",
      "C",
      "H",
    ),
  ),
  ("CSS", ("css", "postcss", "pcss")),
  ("Diff", ("diff", "patch")),
  ("Env", (".env",)),
  ("Go", ("go",)),
  ("Go Mod", ("mod",)),
  ("Go Work", ("work",)),
  (
    "JSON",
    (
      "json",
      "flake.lock",
      "geojson",
      "topojson",
      "prettierrc",
      "json.dist",
      "deno.lock",
    ),
  ),
  (
    "JSONC",
    (
      "jsonc",
      "bun.lock",
      "devcontainer.json",
      "pyrightconfig.json",
      "tsconfig.json",
      "luaurc",
      "swcrc",
      "babelrc",
      "eslintrc",
      "stylelintrc",
      "jshintrc",
    ),
  ),
  ("Markdown", ("md", "mdx", "mdwn", "mdc", "markdown", "MD")),
  ("Markdown-Inline", ()),
  ("Python", ("py", "pyi", "mpy")),
  ("Rust", ("rs",)),
  ("TSX", ("tsx",)),
  ("TypeScript", ("ts", "cts", "mts")),
  ("JavaScript", ("js", "jsx", "mjs", "cjs")),
  ("JSDoc", ()),
  ("Regex", ()),
  ("YAML", ("yml", "yaml", "pixi.lock", "clang-format", "clangd", "bst")),
  (
    "Git Commit",
    ("TAG_EDITMSG", "MERGE_MSG", "COMMIT_EDITMSG", "NOTES_EDITMSG", "EDIT_DESCRIPTION"),
  ),
  ("Zed Keybind Context", ()),
)

# Zed 1.32 assets/settings/default.json `file_types`; settings.json's replace
# them per language.
ZED_DEFAULT_FILE_TYPES: Final[dict[str, tuple[str, ...]]] = {
  "JSONC": (
    "**/.zed/*.json",
    "**/.vscode/**/*.json",
    "**/{zed,Zed}/{settings,keymap,tasks,debug}.json",
    "tsconfig*.json",
  ),
  "Markdown": (".rules", ".cursorrules", ".windsurfrules", ".clinerules"),
  "Env": (".env.*",),
}

# --- The Contract between nvim's Fortran colouring and Zed's -----------------
# lsp-extension/languages/fortran/highlights.scm is nvim-treesitter's Fortran
# highlights, then nvim's `;; extends` additions, converted as its header says.

# Token -> its Zed form (None drops it), in every nvim pattern: Zed 1.32's
# tree-sitter has #match? but not #lua-match?, no spell checking, and no
# per-language theme style (nvim restyles these two captures for Fortran).
QUERY_TOKEN_RULES: Final[dict[str, str | None]] = {
  "#lua-match?": "#match?",
  "@spell": None,
  "@attribute": "@attribute.fortran",
  "@keyword.function": "@keyword.function.fortran",
}

# Vim regex prefix -> Rust regex prefix, at the start of a string.
QUERY_REGEX_PREFIXES: Final[dict[str, str]] = {r'"\\c\\v': '"(?i)'}


class QueryDeviation(NamedTuple):
  """Zed's form of one nvim pattern, beyond QUERY_TOKEN_RULES."""

  reason: str
  zed: str  # replaces nvim's pattern, as written (no token rules apply)
  after: str | None = None  # the nvim pattern it moves behind; None: stays put


# nvim pattern -> its Zed form. One whose nvim pattern is gone is reported.
QUERY_DEVIATIONS: Final[dict[str, QueryDeviation]] = {
  "(subroutine_call (identifier) @function.call)": QueryDeviation(
    reason=(
      "nvim merges this with the earlier-matching `(identifier) @variable`;"
      " Zed paints only the later pattern's capture, so it goes after, as"
      " `function.call.fortran`, the theme key for nvim's merged look."
    ),
    zed="(subroutine_call (identifier) @function.call.fortran)",
    after="(identifier) @variable",
  ),
  '(array_literal ["(/" "/)"] @punctuation.bracket)': QueryDeviation(
    reason=(
      "Zed re-queries every chunk the constructor crosses on each keystroke."
      " `(/` and `/)` parse only inside array_literal (grammar.js), so the"
      " bare form differs only in ERROR nodes: 62 more bracket captures in 9"
      " of 2184 local files (`65 FORMAT(/20X,...`), none fewer."
    ),
    zed='["(/" "/)"] @punctuation.bracket',
  ),
}

# nvim highlight group (highlight.lua M.LINKS targets) -> the Zed theme style
# the semantic token rule of a group linking to it must resolve to.
NVIM_GROUP_STYLES: Final[dict[str, str]] = {
  "Constant": "constant",
  "PreProc": "preproc",
}

# The colouring above needs tree-sitter and fortran-extras' semantic tokens.
SEMANTIC_TOKENS_MODE: Final = "combined"


class NvimTheme(NamedTuple):
  """A Zed theme's nvim counterpart: soft-paper.lua's groups over its `block`
  palette, or colorscheme.lua's onedarkpro `highlights` over onedark.lua's."""

  source: Literal["soft-paper", "onedarkpro"]
  block: str | None  # the palette's `block = { ... }` table; None: the whole file


# Zed theme -> its nvim counterpart.
NVIM_THEMES: Final[dict[str, NvimTheme]] = {
  "Soft Paper Light": NvimTheme("soft-paper", "light"),
  "Soft Paper Dark": NvimTheme("soft-paper", "dark"),
  "One Dark Pro Extended": NvimTheme("onedarkpro", None),
}

# -----------------------------------------------------------------------------

HELIX_FILE_PLACEHOLDER: Final = "%{file_path_absolute}"
ZED_FILE_PLACEHOLDER: Final = "{buffer_path}"
FEATURE_KEYS: Final = ("only-features", "except-features")
PLAIN_KEY: Final = re.compile(r"[A-Za-z0-9_-]+")
# Strings first, so a `//` inside one is kept; then comments; then a comma
# whose next token (past blanks and comments) closes an object or array. The
# lookahead's tokens are atomic: backtracking into a comment would take a `}`
# inside it (`%{file_path_absolute}`) for the closer.
JSONC_TOKEN: Final = re.compile(
  r'"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/|,(?=(?>\s|//[^\n]*|/\*.*?\*/)*[}\]])',
  re.DOTALL,
)
# Sample file names stand in a directory of their own; a wildcard becomes "x".
SAMPLE_DIR: Final = "/w/"
WILDCARD_SAMPLE: Final = "x"
GLOB_SYNTAX: Final = "a glob of literals, *, ?, ** and one level of {a,b}"


class Absent:
  """A key the file does not have (JSON null is a value, so not None)."""


ABSENT: Final = Absent()


class InputError(Exception):
  """An input file cannot be read or parsed."""


def show(value: object) -> str:
  if isinstance(value, Absent):
    return "<absent>"
  return json.dumps(value, ensure_ascii=False)


def child(path: str, key: str) -> str:
  return f"{path}.{key if PLAIN_KEY.fullmatch(key) else json.dumps(key)}"


def dotted(*keys: str) -> str:
  head, *rest = keys
  path = head
  for key in rest:
    path = child(path, key)
  return path


def is_table(value: object) -> TypeIs[Mapping[str, object]]:
  """A JSON object or TOML table: only read, and its keys are strings."""
  return isinstance(value, dict) and all(isinstance(key, str) for key in value)


def is_array(value: object) -> TypeIs[Sequence[object]]:
  return isinstance(value, list)


def is_strings(value: object) -> TypeIs[Sequence[str]]:
  return isinstance(value, list) and all(isinstance(item, str) for item in value)


def get(tree: object, *keys: str) -> object:
  for key in keys:
    if not is_table(tree) or key not in tree:
      return ABSENT
    tree = tree[key]
  return tree


def table(value: object) -> Mapping[str, object]:
  return value if is_table(value) else {}


def strings(value: object) -> Sequence[str]:
  """`value` if it is a list of strings, else empty."""
  return value if is_strings(value) else ()


def same(a: object, b: object) -> bool:
  """Deep equality that tells `true` from `1` and `1` from `1.0`."""
  if type(a) is not type(b):
    return False
  if is_table(a) and is_table(b):
    return a.keys() == b.keys() and all(same(a[key], b[key]) for key in a)
  if is_array(a) and is_array(b):
    return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
  return a == b


def executable(path: str) -> bool:
  file = Path(path)
  return file.is_absolute() and file.is_file() and os.access(file, os.X_OK)


def expand_home(path: str) -> str:
  """`path` as Zed resolves a binary.path, and HOME_LAUNCHER an argument."""
  if path.startswith("~/"):
    return f"{Path.home()}/{path.removeprefix('~/')}"
  return path


def programs(command: str, arguments: Sequence[str], *, zed_expands: bool) -> list[str]:
  """The files Zed runs for a command: it, and the program a wrapper runs."""
  first = expand_home(command) if zed_expands else command
  if zed_expands and command == HOME_LAUNCHER and arguments:
    return [first, expand_home(arguments[0])]
  if command == SH and len(arguments) > 1 and arguments[0] == "-c":
    script = SH_EXEC.fullmatch(arguments[1])
    if script is not None:
      return [first, f"{Path.home()}/{script[1]}"]
  return [first]


def adjusted(
  tree: object, keys: Sequence[str], adjust: Callable[[object], object]
) -> object:
  """`tree` with `adjust` applied to the value at `keys`, where it has one."""
  if not keys:
    return adjust(tree)
  if not is_table(tree) or keys[0] not in tree:
    return tree
  return {**tree, keys[0]: adjusted(tree[keys[0]], keys[1:], adjust)}


def program_dirs(key: str, config: object) -> list[str]:
  """The directories, below the home directory, of server `key`'s PATH_PROGRAMS."""
  found = (below_home(get(config, *keys)) for keys in PATH_PROGRAMS.get(key, ()))
  return [str(Path(relative).parent) for relative in found if relative is not None]


def zed_binary(
  command: object, args: object, path_dirs: Sequence[str]
) -> tuple[object, object]:
  """Zed's binary.path and binary.arguments for Helix's `command` and `args`."""
  if path_dirs and is_strings(args):
    wrapped = sh_exec(command, path_dirs)
    if wrapped is not None:
      return SH, [*wrapped, *args]
  portable = tilde(args)
  if is_array(portable) and not same(portable, args):
    return HOME_LAUNCHER, [tilde(command), *portable]
  return tilde(command), args


def zed_config(key: str, config: object) -> object:
  """Helix's `config` as Zed must send it to server `key`."""
  for keys, form in OPTION_FORMS.get(key, {}).items():
    config = adjusted(config, keys, form)
  for keys in PATH_PROGRAMS.get(key, ()):
    config = adjusted(config, keys, bare_name)
  return config


class Report:
  def __init__(self, deviations: dict[str, Deviation]) -> None:
    self.deviations: dict[str, Deviation] = deviations
    self.explained: dict[str, str] = {
      p: d for d, dev in deviations.items() for p in dev.explains
    }
    self.applied: set[str] = set()  # deviation and explained paths that took effect
    self.drifts: dict[tuple[str, str, str], None] = {}  # ordered set

  def add(self, path: str, expected: str, got: str) -> None:
    if path in self.explained:
      self.applied.add(path)
      return
    self.drifts[path, expected, got] = None

  def compare(self, path: str, expected: object, got: object) -> None:
    """Report each differing leaf of two tables; a list differs as a whole."""
    deviation = self.deviations.get(path)
    if deviation is not None:
      adjusted = deviation.adjust(expected)
      if not same(adjusted, expected):
        self.applied.add(path)
      expected = adjusted
    if is_table(expected) and is_table(got):
      for key in sorted(expected.keys() | got.keys()):
        self.compare(child(path, key), expected.get(key, ABSENT), got.get(key, ABSENT))
    elif not same(expected, got):
      self.add(path, show(expected), show(got))

  def lines(self) -> list[str]:
    out = [
      f"{path}: expected {expected}, got {got}" for path, expected, got in self.drifts
    ]
    out.extend(
      f"DEVIATIONS {show(path)}: expected a change to Helix's value, got none"
      for path in self.deviations
      if path not in self.applied
    )
    out.extend(
      f"DEVIATIONS {show(owner)}.explains {show(path)}: expected a drift, got none"
      for path, owner in self.explained.items()
      if path not in self.applied
    )
    return out


# --- Reading ------------------------------------------------------------------


def strip_jsonc(text: str) -> str:
  """Drop comments and trailing commas outside strings, keeping line numbers."""

  def keep(match: re.Match[str]) -> str:
    token = match[0]
    if token.startswith('"'):
      return token
    return "\n" * token.count("\n")

  return JSONC_TOKEN.sub(keep, text)


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
  obj: dict[str, object] = {}
  for key, value in pairs:
    if key in obj:
      raise InputError(f"duplicate key {show(key)} beside {show(list(obj)[:3])}")
    obj[key] = value
  return obj


def read_text(path: Path) -> str:
  try:
    return path.read_text(encoding="utf-8")
  except OSError as error:
    raise InputError(f"{path}: {error}") from error


def parse_jsonc(text: str, path: Path) -> Mapping[str, object]:
  try:
    tree: object = json.loads(strip_jsonc(text), object_pairs_hook=unique_object)
  except (ValueError, InputError) as error:
    raise InputError(f"{path}: {error}") from error
  if not is_table(tree):
    raise InputError(f"{path}: expected a JSON object")
  return tree


def load_jsonc(path: Path) -> Mapping[str, object]:
  return parse_jsonc(read_text(path), path)


def load_toml(path: Path) -> Mapping[str, object]:
  try:
    with path.open("rb") as file:
      tree: object = tomllib.load(file)
  except (OSError, tomllib.TOMLDecodeError) as error:
    raise InputError(f"{path}: {error}") from error
  return table(tree)


def load_helix(path: Path) -> Mapping[str, object]:
  """languages.toml as HELIX_RESOLVER prints it: each of its home-directory
  forms replaced by the absolute command line, path or program it stands for."""
  command = [sys.executable, str(HELIX_RESOLVER), str(path)]
  try:
    result = subprocess.run(command, check=False, capture_output=True, text=True)
  except OSError as error:
    raise InputError(f"{HELIX_RESOLVER}: {error}") from error
  if result.returncode != 0:
    raise InputError(result.stderr.strip() or f"{HELIX_RESOLVER}: failed on {path}")
  return parse_jsonc(result.stdout, path)


def load_extension_languages(installed: Path) -> dict[str, tuple[str, ...]]:
  """Each installed extension language's path_suffixes, sorted by name."""
  if not installed.is_dir():
    raise InputError(f"{installed}: expected Zed's installed extensions directory")
  languages: dict[str, tuple[str, ...]] = {}
  for config in installed.glob("*/languages/*/config.toml"):
    tree = load_toml(config)
    name = tree.get("name")
    if not isinstance(name, str) or name in languages:
      raise InputError(f"{config}: expected a language name no other one has")
    languages[name] = tuple(strings(tree.get("path_suffixes")))
  return dict(sorted(languages.items()))


# --- File types ---------------------------------------------------------------


class GlobError(Exception):
  """A glob uses syntax outside GLOB_SYNTAX."""


def expand_braces(glob: str) -> list[str]:
  """`a{b,c}d` -> `abd`, `acd`: globset's alternates, one level deep."""
  start = glob.find("{")
  if start < 0:
    if "}" in glob:
      raise GlobError(glob)
    return [glob]
  end = glob.find("}", start)
  if end < 0 or "{" in glob[start + 1 : end]:
    raise GlobError(glob)
  return [
    glob[:start] + alternative + rest
    for alternative in glob[start + 1 : end].split(",")
    for rest in expand_braces(glob[end + 1 :])
  ]


def recursive_component(at: int, last: int) -> str:
  """globset's regex for a `**` component at index `at` of `last + 1`."""
  if at == 0:
    return "(?:/?|.*/)"
  if at == last:
    return "/.*"
  return "(?:/|/.*/)"


def glob_regex(glob: str) -> str:
  """globset's regex for a brace-free glob: Glob::new leaves literal_separator
  off, so `*` and `?` cross `/`."""
  if "[" in glob or "\\" in glob:
    raise GlobError(glob)
  parts = glob.split("/")
  if parts == ["**"]:
    return ".*"
  out: list[str] = []
  for at, part in enumerate(parts):
    if part == "**":
      out.append(recursive_component(at, len(parts) - 1))
      continue
    if "**" in part:
      raise GlobError(glob)
    if at > 0 and parts[at - 1] != "**":
      out.append("/")
    out.extend(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in part)
  return "".join(out)


def sample_path(name: str) -> str:
  return name if name.startswith("/") else SAMPLE_DIR + name


def glob_samples(glob: str) -> list[str]:
  """One path per alternative of `glob` that the alternative matches."""
  return [
    sample_path(re.sub(r"\*+|\?", WILDCARD_SAMPLE, alternative))
    for alternative in expand_braces(glob)
  ]


def suffix_samples(suffix: str) -> list[str]:
  """The paths a Zed suffix claims: an extension, a whole name, a dotfile."""
  return [sample_path(name) for name in (f"x.{suffix}", suffix, f".{suffix}")]


class GlobSet(NamedTuple):
  text: str
  patterns: tuple[re.Pattern[str], ...]

  @classmethod
  def of(cls, text: str) -> "GlobSet":
    patterns = (re.compile(glob_regex(a), re.DOTALL) for a in expand_braces(text))
    return cls(text, tuple(patterns))

  def matches(self, path: str) -> bool:
    return any(pattern.fullmatch(path) for pattern in self.patterns)


def rust_extension(path: str) -> str | None:
  """Rust's Path::extension, which Helix looks file-types up by."""
  before, dot, after = path.rpartition("/")[2].rpartition(".")
  return after if dot and before else None


class HelixFileTypes:
  """languages.toml's file-types, matched as Helix 25.07 does
  (helix-core/src/syntax.rs Loader::language_for_filename): the longest
  matching glob, else the extension. Helix prefixes a glob that does not start
  with `/` or `*/` with `*/` and matches it against the absolute path."""

  def __init__(self, languages: object, report: Report) -> None:
    self.report: Report = report
    self.extensions: dict[str, list[str]] = {}
    self.globs: list[tuple[str, GlobSet]] = []
    # One list of sample paths per file-types entry, in file order.
    self.entries: list[list[str]] = []
    for language in languages if is_array(languages) else ():
      name = str(get(language, "name"))
      file_types = get(language, "file-types")
      for entry in file_types if is_array(file_types) else ():
        self.add(name, entry)
    for extension, owners in self.extensions.items():
      if len(owners) > 1:
        path = f"languages.toml:file-types[{show(extension)}]"
        self.report.add(path, "one language", show(owners))

  def add(self, name: str, entry: object) -> None:
    glob = get(entry, "glob")
    origin = f"languages.toml:language.{name}.file-types"
    try:
      if isinstance(entry, str):
        self.extensions.setdefault(entry, []).append(name)
        self.entries.append([sample_path(f"x.{entry}")])
      elif isinstance(glob, str):
        prefixed = glob if glob.startswith(("/", "*/")) else f"*/{glob}"
        self.globs.append((name, GlobSet.of(prefixed)))
        self.entries.append(glob_samples(glob))
      else:
        self.report.add(origin, "an extension or { glob = ... }", show(entry))
    except GlobError:
      self.report.add(origin, GLOB_SYNTAX, show(glob))

  def language_for(self, path: str) -> str | None:
    matched = [(len(g.text), name) for name, g in self.globs if g.matches(path)]
    if matched:
      longest = max(length for length, _ in matched)
      owners = sorted({name for length, name in matched if length == longest})
      if len(owners) == 1:
        return owners[0]
      path_key = f"languages.toml:file-types[{show(path)}]"
      self.report.add(path_key, "one longest glob", show(owners))
      return None
    extension = rust_extension(path)
    owners = self.extensions.get(extension, []) if extension is not None else []
    return owners[0] if len(owners) == 1 else None


class ZedLanguage(NamedTuple):
  name: str
  suffixes: tuple[str, ...]
  file_types: tuple[GlobSet, ...]  # settings.json `file_types`


def zed_language_for(languages: Sequence[ZedLanguage], path: str) -> str | None:
  """Zed 1.32 crates/language/src/available_languages.rs find_for_file, by
  path alone: the last-registered language with the longest matching
  candidate, a `file_types` match winning ties and, once found, everything
  still to come."""
  name = path.rpartition("/")[2]
  candidates = (name.rsplit(".", 1)[-1], name, path)
  best: tuple[str, int] | None = None
  for language in reversed(languages):
    floor = 0 if best is None else best[1]
    custom = next(
      (len(c) for c in candidates if any(g.matches(c) for g in language.file_types)),
      None,
    )
    if custom is not None:
      if custom >= floor:
        return language.name
      continue
    default = max(
      (
        next((len(c) for c in candidates if c == s or c.endswith(f".{s}")), 0)
        for s in language.suffixes
      ),
      default=0,
    )
    if default > floor:
      best = (language.name, default)
  return None if best is None else best[0]


# --- Checks -------------------------------------------------------------------


class Mirror:
  def __init__(
    self,
    helix: Mapping[str, object],
    settings: Mapping[str, object],
    extension: Mapping[str, object],
    extension_languages: Mapping[str, tuple[str, ...]],
  ) -> None:
    self.helix_servers: Mapping[str, object] = table(helix.get("language-server"))
    self.helix_languages: object = helix.get("language", [])
    self.settings: Mapping[str, object] = settings
    self.extension_servers: Mapping[str, object] = table(
      extension.get("language_servers")
    )
    self.extension_languages: Mapping[str, tuple[str, ...]] = extension_languages
    self.report: Report = Report(DEVIATIONS)

  def check(self) -> Report:
    used: dict[str, None] = {}  # ordered set of Helix servers mapped languages use
    for language in self.helix_languages if is_array(self.helix_languages) else ():
      self.check_helix_language(table(language), used)
    for server in used:
      self.check_server(server)
    self.check_extension_languages()
    self.check_file_types()
    self.check_executables()
    return self.report

  def zed_languages(self) -> list[ZedLanguage]:
    """Zed's languages in registration order, with their `file_types`."""
    file_types = {
      **ZED_DEFAULT_FILE_TYPES,
      **{
        name: tuple(strings(globs))
        for name, globs in table(self.settings.get("file_types")).items()
      },
    }
    native = dict(ZED_NATIVE_LANGUAGES)
    suffixes = native | {
      name: found
      for name, found in self.extension_languages.items()
      if name not in native
    }
    return [
      ZedLanguage(name, found, self.file_type_globs(name, file_types.get(name, ())))
      for name, found in suffixes.items()
    ]

  def file_type_globs(self, name: str, globs: Sequence[str]) -> tuple[GlobSet, ...]:
    compiled: list[GlobSet] = []
    for glob in globs:
      try:
        compiled.append(GlobSet.of(glob))
      except GlobError:
        self.report.add(dotted("file_types", name), GLOB_SYNTAX, show(glob))
    return tuple(compiled)

  def check_file_types(self) -> None:
    """Report, per file-types entry, the first sample path Helix and Zed open
    as different languages."""
    helix = HelixFileTypes(self.helix_languages, self.report)
    zed = self.zed_languages()
    mapped = frozenset(LANGUAGES.values())
    entries = list(helix.entries)
    for language in (z for z in zed if z.name in mapped):
      entries.extend(suffix_samples(s) for s in language.suffixes)
      for glob in language.file_types:
        if "/" in glob.text:
          entries.append(glob_samples(glob.text))
        else:
          entries.extend(suffix_samples(s) for s in expand_braces(glob.text))
    reported: set[str] = set()
    for samples in entries:
      for path in samples:
        mismatch = self.file_type_mismatch(helix, zed, path)
        if mismatch is None:
          continue
        if path not in reported:
          reported.add(path)
          name = path.removeprefix(SAMPLE_DIR)
          self.report.add(f"file_types[{show(name)}]", *mismatch)
        break

  @staticmethod
  def file_type_mismatch(
    helix: HelixFileTypes, zed: Sequence[ZedLanguage], path: str
  ) -> tuple[str, str] | None:
    """(expected, got) when Zed opens `path` unlike Helix; None when Helix's
    language for it is unknown here (none, or only built-in)."""
    helix_name = helix.language_for(path)
    if helix_name is None:
      return None
    expected = LANGUAGES.get(helix_name)
    got = zed_language_for(zed, path)
    shown = "no language" if got is None else show(got)
    if expected is None:
      if got in LANGUAGES.values():
        return f"a language LANGUAGES does not map to (Helix {helix_name})", shown
      return None
    if got != expected:
      return f"{show(expected)} (Helix {helix_name})", shown
    return None

  def check_helix_language(
    self, language: Mapping[str, object], used: dict[str, None]
  ) -> None:
    name = str(language.get("name"))
    zed = LANGUAGES.get(name)
    servers = language.get(
      "language-servers", [] if name in HELIX_ADDED_LANGUAGES else ABSENT
    )
    if zed is None:
      if servers not in (ABSENT, []) or "formatter" in language:
        self.report.add(
          f"languages.toml:language.{name}", "a Zed language in LANGUAGES", "none"
        )
      return
    if not is_array(servers):
      self.report.add(
        f"languages.toml:language.{name}.language-servers", "a list", show(servers)
      )
      return
    names: list[str] = []
    for entry in servers:
      server = str(get(entry, "name")) if is_table(entry) else str(entry)
      names.append(server)
      used[server] = None
      self.check_features(zed, server, table(entry))
    self.check_server_list(zed, names)
    self.check_language_ids(language.get("language-id", name), zed, names)
    self.check_formatter(name, zed, language.get("formatter", ABSENT))
    self.report.compare(
      dotted("languages", zed, "format_on_save"),
      "on" if language.get("auto-format") is True else "off",
      get(self.settings, "languages", zed, "format_on_save"),
    )

  def check_features(self, zed: str, server: str, entry: Mapping[str, object]) -> None:
    """Zed cannot restrict a server's features; a DEVIATION must explain Helix's."""
    restriction = {key: entry[key] for key in FEATURE_KEYS if key in entry}
    if restriction:
      path = f"{dotted('languages', zed, 'language_servers')}[{server}]"
      self.report.add(path, show(restriction), "all features")

  def check_server_list(self, zed: str, names: list[str]) -> None:
    path = dotted("languages", zed, "language_servers")
    ids = get(self.settings, "languages", zed, "language_servers")
    if not is_strings(ids):
      self.report.add(path, "a list of server ids", show(ids))
      return
    if "..." in ids:
      self.report.add(path, 'no "..." (only the listed servers)', show(ids))
    enabled = [i for i in ids if not i.startswith("!") and i != "..."]
    first_disabled = next((n for n, i in enumerate(ids) if i.startswith("!")), len(ids))
    if any(i in enabled for i in ids[first_disabled:]):
      self.report.add(path, 'enabled ids, then only "!" ids', show(ids))
    self.report.compare(
      path,
      [SERVER_KEYS.get(n, n) for n in names],
      [i for i in enabled if i not in NVIM_ONLY],
    )

  def check_language_ids(self, language_id: object, zed: str, names: list[str]) -> None:
    """Helix tells its servers `language-id`, else the language name; the
    extension's servers must hear the same. Zed sends an extension server its
    `language_ids` entry, else the lowercased language name (crates/language
    CachedLspAdapter::language_id)."""
    for server_id in (SERVER_KEYS.get(n, n) for n in names):
      if server_id not in EXTENSION_SERVERS:
        continue
      got = get(self.extension_servers, server_id, "language_ids", zed)
      self.report.compare(
        dotted("extension.toml:language_servers", server_id, "language_ids", zed),
        language_id,
        zed.lower() if isinstance(got, Absent) else got,
      )

  def check_formatter(self, name: str, zed: str, formatter: object) -> None:
    path = dotted("languages", zed, "formatter")
    got = get(self.settings, "languages", zed, "formatter")
    if is_array(got) and len(got) == 1:
      got = got[0]
    if isinstance(formatter, Absent):
      if externals(got):
        self.report.add(path, "no external formatter", show(got))
      return
    arguments: list[str] = []
    for arg in strings(get(formatter, "args")):
      translated = arg.replace(HELIX_FILE_PLACEHOLDER, ZED_FILE_PLACEHOLDER)
      if "%{" in translated:
        self.report.add(
          f"languages.toml:language.{name}.formatter", "a Zed placeholder", show(arg)
        )
      arguments.append(translated)
    command = get(formatter, "command")
    wrapped = sh_exec(command)
    external = (
      {"command": command, "arguments": arguments}
      if wrapped is None
      else {"command": SH, "arguments": [*wrapped, *arguments]}
    )
    self.report.compare(path, {"external": external}, got)

  def check_server(self, server: str) -> None:
    key = SERVER_KEYS.get(server)
    if key is None:
      self.report.add(
        f"languages.toml:language-server.{server}", "a Zed id in SERVER_KEYS", "none"
      )
      return
    helix = self.helix_servers.get(server, ABSENT)
    if not is_table(helix):
      path = f"languages.toml:language-server.{server}"
      self.report.add(path, "a definition with an absolute command", show(helix))
      return
    lsp = get(self.settings, "lsp", key)
    config = helix.get("config", ABSENT)
    path, arguments = zed_binary(
      helix.get("command", ABSENT), helix.get("args", []), program_dirs(key, config)
    )
    self.report.compare(
      dotted("lsp", key, "binary", "path"), path, get(lsp, "binary", "path")
    )
    self.report.compare(
      dotted("lsp", key, "binary", "arguments"),
      arguments,
      get(lsp, "binary", "arguments"),
    )
    if "environment" in helix:
      self.report.compare(
        dotted("lsp", key, "binary", "env"),
        helix["environment"],
        get(lsp, "binary", "env"),
      )
    # Helix sends `config` as initializationOptions and answers
    # workspace/configuration from it.
    expected = zed_config(key, config)
    for field in ("initialization_options", "settings"):
      self.report.compare(dotted("lsp", key, field), expected, get(lsp, field))

  def check_extension_languages(self) -> None:
    for zed, language in table(self.settings.get("languages")).items():
      for server_id in strings(get(language, "language_servers")):
        if server_id not in EXTENSION_SERVERS:
          continue
        entry = get(self.extension_servers, server_id)
        registered = strings(get(entry, "languages"))
        legacy = get(entry, "language")  # Zed reads the deprecated `language` too
        if zed not in registered and zed != legacy:
          path = dotted("extension.toml:language_servers", server_id, "languages")
          self.report.add(
            path, f"to contain {show(zed)}", show(get(entry, "languages"))
          )

  def check_executables(self) -> None:
    lsp = table(self.settings.get("lsp"))
    for key in sorted(NVIM_ONLY - lsp.keys()):
      self.report.add(
        dotted("lsp", key, "binary", "path"), "an executable file", "<absent>"
      )
    for key, entry in lsp.items():
      path = dotted("lsp", key, "binary", "path")
      self.require_executable(path, get(entry, "binary"), "path", zed_expands=True)
    for zed, language in table(self.settings.get("languages")).items():
      for external in externals(get(language, "formatter")):
        path = dotted("languages", zed, "formatter", "external", "command")
        self.require_executable(path, external, "command", zed_expands=False)

  def require_executable(
    self, path: str, entry: object, command_key: str, *, zed_expands: bool
  ) -> None:
    """Every file Zed runs for `entry`'s command must be an executable; Zed
    expands ~/ in a server's binary.path (`zed_expands`), not in a formatter's."""
    expected = "an absolute path to an executable file"
    command = get(entry, command_key)
    if isinstance(command, Absent):
      return
    if not isinstance(command, str):
      self.report.add(path, expected, show(command))
      return
    arguments = strings(get(entry, "arguments"))
    for program in programs(command, arguments, zed_expands=zed_expands):
      if not executable(program):
        self.report.add(path, expected, show(program))


def externals(formatter: object) -> list[object]:
  """The `external` table of each external formatter."""
  formatters = formatter if is_array(formatter) else (formatter,)
  return [
    external
    for f in formatters
    if not isinstance(external := get(f, "external"), Absent)
  ]


# --- Fortran colouring ----------------------------------------------------------

# A string, a comment, a bracket, or a run of anything else (node and field
# names, captures, predicates, anchors, quantifiers); a lone `"` is an
# unterminated string.
QUERY_TOKEN: Final = re.compile(
  r'"(?:[^"\\\n]|\\.)*"|;[^\n]*|[()\[\]]|[^\s()\[\]";]+|"'
)
OPENERS: Final = frozenset("([")
CLOSERS: Final = frozenset(")]")
QUANTIFIERS: Final = frozenset("*+?")
# nvim reads a query file's leading comment lines for `;; extends`: without
# it, the file replaces nvim-treesitter's query instead of adding to it.
EXTENDS_MODELINE: Final = re.compile(
  r"(?:[ \t]*(?:;[^\n]*)?\n)*?[ \t]*;+[ \t]*extends\b"
)
ELIDE_CONTEXT: Final = 30  # characters kept around the part two patterns differ in
SHOWN_PATTERN: Final = 120  # characters of a pattern the other side lacks
ZED_QUERY: Final = "languages/fortran/highlights.scm"


class Pattern(NamedTuple):
  """One top-level pattern of a query, comments dropped."""

  tokens: tuple[str, ...]
  origin: str  # `file:line` it starts on

  def text(self) -> str:
    return pattern_text(self.tokens)


def pattern_text(tokens: Sequence[str]) -> str:
  """Tokens one space apart, none inside brackets' edges: the form compared."""
  out: list[str] = []
  previous = "("
  for token in tokens:
    if previous not in OPENERS and token not in CLOSERS:
      out.append(" ")
    out.append(token)
    previous = token
  return "".join(out)


def query_patterns(text: str, label: str) -> list[Pattern]:
  """`text`'s top-level patterns: a node, alternation or string, with the
  captures and quantifier after it."""
  starts: list[tuple[list[str], int]] = []
  depth = 0
  for match in QUERY_TOKEN.finditer(text):
    token = match[0]
    if token.startswith(";"):
      continue
    if token == '"' or (depth == 0 and token in CLOSERS):
      line = text.count("\n", 0, match.start()) + 1
      raise InputError(f"{label}:{line}: unbalanced {token}")
    if depth == 0 and not (token.startswith("@") or token in QUANTIFIERS) or not starts:
      starts.append(([], match.start()))
    starts[-1][0].append(token)
    depth += (token in OPENERS) - (token in CLOSERS)
  if depth:
    raise InputError(f"{label}: unclosed bracket at the end")
  return [
    Pattern(tuple(tokens), f"{label}:{text.count(chr(10), 0, start) + 1}")
    for tokens, start in starts
  ]


def one_pattern(text: str) -> tuple[str, ...]:
  (pattern,) = query_patterns(text, "check-lsp-mirror.py")
  return pattern.tokens


def zed_tokens(tokens: Sequence[str], used: set[str]) -> tuple[str, ...]:
  """`tokens` under QUERY_TOKEN_RULES and QUERY_REGEX_PREFIXES; `used` gets
  the rules that applied."""
  out: list[str] = []
  for token in tokens:
    if token in QUERY_TOKEN_RULES:
      used.add(token)
      if (rule := QUERY_TOKEN_RULES[token]) is not None:
        out.append(rule)
      continue
    vim = next((v for v in QUERY_REGEX_PREFIXES if token.startswith(v)), None)
    if vim is None:
      out.append(token)
    else:
      used.add(vim)
      out.append(QUERY_REGEX_PREFIXES[vim] + token.removeprefix(vim))
  return tuple(out)


def port_captures() -> frozenset[str]:
  """The capture names the port gives in place of nvim's (without the `@`)."""
  renamed = {r for r in QUERY_TOKEN_RULES.values() if r is not None}
  for nvim, deviation in QUERY_DEVIATIONS.items():
    renamed.update(set(one_pattern(deviation.zed)) - set(one_pattern(nvim)))
  return frozenset(t[1:] for t in renamed if t.startswith("@"))


def find_pattern(patterns: Sequence[Pattern], nvim: str) -> int | None:
  """Where nvim's pattern `nvim`, converted, is in `patterns`."""
  tokens = zed_tokens(one_pattern(nvim), set())
  return next((n for n, p in enumerate(patterns) if p.tokens == tokens), None)


def expected_query(report: Report, nvim: Sequence[Pattern]) -> list[Pattern]:
  """nvim's patterns as Zed's query must have them; a rule or deviation that
  no longer applies is reported, so none outlives its reason."""
  used: set[str] = set()
  patterns = [p._replace(tokens=zed_tokens(p.tokens, used)) for p in nvim]
  for table_name, rules in (
    ("QUERY_TOKEN_RULES", QUERY_TOKEN_RULES),
    ("QUERY_REGEX_PREFIXES", QUERY_REGEX_PREFIXES),
  ):
    for rule in (r for r in rules if r not in used):
      report.add(f"{table_name} {show(rule)}", "a token of nvim's patterns", "none")
  for key, deviation in QUERY_DEVIATIONS.items():
    at = find_pattern(patterns, key)
    if at is None:
      report.add(f"QUERY_DEVIATIONS {show(key)}", "an nvim pattern", "none")
      continue
    origin = patterns.pop(at).origin
    if deviation.after is not None:
      behind = find_pattern(patterns, deviation.after)
      if behind is None:
        report.add(f"QUERY_DEVIATIONS {show(key)}.after", "an nvim pattern", "none")
      else:
        at = behind + 1
    patterns.insert(at, Pattern(one_pattern(deviation.zed), origin))
  return patterns


def common_length(a: str, b: str) -> int:
  """The length of the longest prefix `a` and `b` share."""
  return next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def elide(a: str, b: str) -> tuple[str, str]:
  """`a` and `b` cut to the part they differ in, with some context."""
  head = common_length(a, b)
  tail = common_length(a[head:][::-1], b[head:][::-1])
  start = max(head - ELIDE_CONTEXT, 0)

  def cut(text: str) -> str:
    end = min(len(text) - tail + ELIDE_CONTEXT, len(text))
    return f"{'…' * (start > 0)}{text[start:end]}{'…' * (end < len(text))}"

  return cut(a), cut(b)


def shown(text: str) -> str:
  return f"`{text[:SHOWN_PATTERN]}{'…' * (len(text) > SHOWN_PATTERN)}`"


def compare_queries(
  report: Report, expected: Sequence[Pattern], zed: Sequence[Pattern]
) -> None:
  """One drift per pattern Zed's query lacks, adds or has differently."""
  want = [p.text() for p in expected]
  have = [p.text() for p in zed]
  matcher = difflib.SequenceMatcher(None, want, have, autojunk=False)
  for op, i1, i2, j1, j2 in matcher.get_opcodes():
    if op == "equal":
      continue
    pairs = min(i2 - i1, j2 - j1)
    for i, j in zip(range(i1, i1 + pairs), range(j1, j1 + pairs), strict=True):
      a, b = elide(want[i], have[j])
      report.add(zed[j].origin, f"`{a}` ({expected[i].origin})", f"`{b}`")
    at = zed[j2].origin if j2 < len(zed) else f"{ZED_QUERY} (end)"
    for i in range(i1 + pairs, i2):
      report.add(at, f"{shown(want[i])} ({expected[i].origin})", "none")
    for j in range(j1 + pairs, j2):
      report.add(zed[j].origin, "none", shown(have[j]))


class NvimStyle(NamedTuple):
  """One `["@group"] = { ... }` of an nvim theme."""

  origin: str  # `file:line`
  fg: str | None  # "#rrggbb", lowercase
  bold: bool | None  # None: not set
  italic: bool | None
  link: str | None


class Theme(NamedTuple):
  name: str
  where: str  # where a missing syntax key goes
  styles: Mapping[str, Mapping[str, object]]  # syntax keys, overrides merged in
  nvim: Mapping[str, NvimStyle]  # the counterpart's @groups; empty: none


def theme_key(capture: str, keys: Iterable[str]) -> str | None:
  """Zed's capture -> theme key rule: the capture or its longest prefix ending
  at a dot that is a key (crates/syntax_theme SyntaxTheme::highlight_id)."""
  parts = capture.split(".")
  return next(
    (key for n in range(len(parts), 0, -1) if (key := ".".join(parts[:n])) in keys),
    None,
  )


# A table of fields whose strings may hold braces (onedarkpro's "${yellow}").
LUA_GROUP: Final = re.compile(r'\["(@[\w.]+)"\]\s*=\s*\{((?:[^{}"]|"[^"\n]*")*)\}')
LUA_ATTRIBUTE: Final = re.compile(r'(\w+)\s*=\s*(\w+\.\w+|"[^"\n]*"|true|false)')
PALETTE_COLOUR: Final = re.compile(r'^\s*(\w+)\s*=\s*"(#[0-9A-Fa-f]{6})"', re.MULTILINE)
PALETTE_REFERENCE: Final = re.compile(r'c\.(\w+)|"\$\{(\w+)\}"')


def nvim_palette(text: str, path: Path, block: str | None) -> dict[str, str]:
  """Colour name -> "#rrggbb" of the `block = { ... }` table, or of the whole
  file; the first definition of a name wins."""
  if block is not None:
    found = re.search(
      rf"^(\s*){re.escape(block)}\s*=\s*\{{\n(.*?)^\1\}}",
      text,
      re.MULTILINE | re.DOTALL,
    )
    if found is None:
      raise InputError(f"{path}: no palette table `{block} = {{ ... }}`")
    text = text[found.start(2) : found.end(2)]
  palette: dict[str, str] = {}
  for name, colour in PALETTE_COLOUR.findall(LUA_COMMENT.sub("", text)):
    palette.setdefault(name, colour.lower())
  return palette


def nvim_colour(value: str, palette: Mapping[str, str], origin: str) -> str:
  """A `fg` value: `c.name`, `"${name}"` or `"#rrggbb"`, as "#rrggbb"."""
  reference = PALETTE_REFERENCE.fullmatch(value)
  if reference is None:
    colour = value.strip('"').lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", colour):
      raise InputError(f"{origin}: fg {value} is no palette colour or #rrggbb")
    return colour
  name = reference[1] or reference[2]
  if name not in palette:
    raise InputError(f"{origin}: no palette colour {show(name)}")
  return palette[name]


def nvim_groups(
  text: str, path: Path, palette: Mapping[str, str]
) -> dict[str, NvimStyle]:
  """@group -> its style, of every `["@group"] = { ... }` in `text` (the
  last of a group wins, as in a Lua table literal)."""
  text = LUA_COMMENT.sub("", text)
  groups: dict[str, NvimStyle] = {}
  for found in LUA_GROUP.finditer(text):
    origin = f"{path.name}:{text.count(chr(10), 0, found.start()) + 1}"
    attributes = dict(LUA_ATTRIBUTE.findall(found[2]))
    fg = attributes.get("fg")
    link = attributes.get("link")
    groups[found[1]] = NvimStyle(
      origin=origin,
      fg=None if fg is None else nvim_colour(fg, palette, origin),
      bold=lua_flag(attributes.get("bold")),
      italic=lua_flag(attributes.get("italic")),
      link=None if link is None else link.strip('"'),
    )
  return groups


def lua_flag(value: str | None) -> bool | None:
  return None if value is None else value == "true"


def nvim_group(capture: str, groups: Mapping[str, NvimStyle]) -> str | None:
  """The exact @group nvim paints a Fortran capture with: `@C.fortran` before
  `@C`; a port-renamed `C.fortran` is nvim's `@C.fortran`."""
  names = (
    [f"@{capture}"]
    if capture.endswith(".fortran")
    else [f"@{capture}.fortran", f"@{capture}"]
  )
  return next((name for name in names if name in groups), None)


def linked(group: str, groups: Mapping[str, NvimStyle]) -> list[str]:
  """`group` and the groups its links lead to, as far as `groups` defines."""
  chain = [group]
  while (link := groups[chain[-1]].link) is not None and link not in chain:
    chain.append(link)
    if link not in groups:
      break
  return chain


def zed_colour(value: object) -> object:
  """A theme colour as "#rrggbb" when it is opaque, else as written."""
  if isinstance(value, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}(?:[fF]{2})?", value):
    return value[:7].lower()
  return value


BOLD_WEIGHT: Final = 700


def style_drifts(
  nvim: NvimStyle, zed: Mapping[str, object]
) -> list[tuple[str, str, object]]:
  """(Zed field, nvim's value shown, Zed's value) of each look that differs."""
  weight = zed.get("font_weight", ABSENT)
  bold = isinstance(weight, int | float) and weight >= BOLD_WEIGHT
  italic = zed.get("font_style") == "italic"
  drifts: list[tuple[str, str, object]] = []
  colour = zed_colour(zed.get("color", ABSENT))
  if nvim.fg is not None and colour != nvim.fg:
    drifts.append(("color", show(nvim.fg), colour))
  if nvim.bold is not None and bold != nvim.bold:
    want = f"{BOLD_WEIGHT} or more" if nvim.bold else f"under {BOLD_WEIGHT}"
    drifts.append(("font_weight", want, weight))
  if nvim.italic is not None and italic != nvim.italic:
    want = show("italic") if nvim.italic else "not italic"
    drifts.append(("font_style", want, zed.get("font_style", ABSENT)))
  return drifts


def theme_list(tree: Mapping[str, object]) -> list[Mapping[str, object]]:
  themes = tree.get("themes")
  return [table(t) for t in themes] if is_array(themes) else []


def find_theme(name: str, files: Sequence[Path]) -> Mapping[str, object] | None:
  needle = json.dumps(name)  # skip parsing the files that cannot hold it
  for file in files:
    text = read_text(file)
    if needle not in text:
      continue
    for theme in theme_list(parse_jsonc(text, file)):
      if theme.get("name") == name:
        return theme
  return None


def selected_themes(settings: Mapping[str, object]) -> list[tuple[str, str]]:
  """(settings path, name) of each theme `theme` selects."""
  selection = settings.get("theme")
  if isinstance(selection, str):
    return [("theme", selection)]
  return [
    (dotted("theme", mode), name)
    for mode in ("light", "dark")
    if isinstance(name := get(selection, mode), str)
  ]


class ColouringInputs(NamedTuple):
  settings: Mapping[str, object]
  nvim_treesitter: Path  # nvim-treesitter's queries/fortran/highlights.scm
  nvim_highlights: Path  # nvim's queries/fortran/highlights.scm
  zed_highlights: Path
  semantic_tokens: Path  # andrew/fortran/lsp_semantic_tokens.lua
  highlight_lua: Path  # andrew/fortran/highlight.lua
  themes: Path  # Zed's themes/ directory
  installed: Path  # Zed's installed extensions
  soft_paper: Path  # andrew/themes/soft-paper.lua
  colorscheme: Path  # andrew/plugins/colorscheme.lua (onedarkpro's highlights)
  onedarkpro_palette: Path  # onedarkpro.nvim's themes/onedark.lua


LUA_COMMENT: Final = re.compile(r"--[^\n]*")
LUA_STRING: Final = re.compile(r'"([^"\\\n]*)"')
LUA_FIELD: Final = re.compile(r'(\w+)\s*=\s*"?(\w+)"?')
LEGEND_TYPES: Final = re.compile(
  r"^M\.LEGEND\s*=\s*\{\s*tokenTypes\s*=\s*\{([^}]*)\}", re.MULTILINE
)


def lua_table(text: str, path: Path, assignment: str) -> str:
  """The body of the one-level table literal `assignment = { ... }`."""
  found = re.search(
    rf"^{re.escape(assignment)}\s*=\s*\{{([^{{}}]*)\}}", text, re.MULTILINE
  )
  if found is None:
    raise InputError(f"{path}: no table literal `{assignment} = {{ ... }}`")
  return LUA_COMMENT.sub("", found[1])


def token_groups(inputs: ColouringInputs) -> dict[str, str]:
  """fortran-extras' token types -> the nvim group their highlight.lua group
  links to: the legend, TYPE_OF_GROUP's index into it, and M.LINKS."""
  path = inputs.semantic_tokens
  text = read_text(path)
  legend = LEGEND_TYPES.search(text)
  if legend is None:
    raise InputError(f"{path}: no `M.LEGEND = {{ tokenTypes = {{ ... }}`")
  types = LUA_STRING.findall(LUA_COMMENT.sub("", legend[1]))
  group_of = {
    int(index): group
    for group, index in LUA_FIELD.findall(lua_table(text, path, "local TYPE_OF_GROUP"))
  }
  links = dict(
    LUA_FIELD.findall(
      lua_table(read_text(inputs.highlight_lua), inputs.highlight_lua, "M.LINKS")
    )
  )
  out: dict[str, str] = {}
  for index, token_type in enumerate(types):
    group = group_of.get(index)
    if group is None or group not in links:
      raise InputError(f"{path}: no M.LINKS group for token type {show(token_type)}")
    out[token_type] = links[group]
  return out


class Colouring:
  """Zed paints Fortran as nvim does: the same highlights patterns, the same
  semantic token colours, and theme keys for all of them."""

  def __init__(self, report: Report, inputs: ColouringInputs) -> None:
    self.report: Report = report
    self.inputs: ColouringInputs = inputs
    self.settings: Mapping[str, object] = inputs.settings
    self.rules_path: str = dotted("global_lsp_settings", "semantic_token_rules")

  def check(self) -> None:
    zed = query_patterns(read_text(self.inputs.zed_highlights), ZED_QUERY)
    compare_queries(self.report, expected_query(self.report, self.nvim_patterns()), zed)
    self.check_semantic_tokens_mode()
    styles = self.check_token_rules(token_groups(self.inputs))
    captures = dict.fromkeys(
      t[1:]
      for p in zed
      for t in p.tokens
      if t.startswith("@") and not t.startswith("@_")
    )
    for theme in self.themes():
      self.check_captures(theme, captures)
      self.check_nvim_styles(theme, captures)
      for token_type, (style, rule) in styles.items():
        self.check_token_style(theme, token_type, style, rule)

  def check_captures(self, theme: Theme, captures: Iterable[str]) -> None:
    """Each capture has a theme key, its own if the port made the name up: a
    made-up name taking its prefix's key paints as nvim's name would."""
    made_up = port_captures()
    for capture in captures:
      if capture in made_up and capture not in theme.styles:
        self.report.add(theme.where, f"the key {show(capture)} (a port name)", "none")
      elif theme_key(capture, theme.styles) is None:
        self.report.add(theme.where, f"a key for @{capture}", "none")

  def check_nvim_styles(self, theme: Theme, captures: Iterable[str]) -> None:
    """Each capture whose exact @group the counterpart nvim theme defines
    resolves to that group's look, by its own key or by Zed's prefix
    fallback. A capture with no key at all is check_captures' report."""
    for capture in captures:
      group = nvim_group(capture, theme.nvim)
      if group is None:
        continue
      if group.endswith(".fortran") and not capture.endswith(".fortran"):
        self.report.add(
          f"QUERY_TOKEN_RULES @{capture}",
          f"@{capture}.fortran, nvim's Fortran style ({theme.nvim[group].origin})",
          "none",
        )
        continue
      self.check_nvim_style(theme, capture, linked(group, theme.nvim))

  def check_nvim_style(self, theme: Theme, capture: str, chain: Sequence[str]) -> None:
    """The style Zed resolves `capture` to is that of the last group of
    `chain`, nvim's group and those its links lead to; when nvim's file
    does not define that group, the key is one of `chain`'s names."""
    key = theme_key(capture, theme.styles)
    if key is None:
      return
    via = "" if key == capture else f" (by the prefix key {show(key)})"
    nvim = theme.nvim.get(chain[-1])
    if nvim is None or nvim.link is not None:
      names = [name[1:] for name in chain]
      if key not in names:
        self.report.add(
          child(theme.where, capture),
          f"the key {' or '.join(map(show, names))}, as nvim's {chain[0]} links",
          f"{show(key)}{via}",
        )
      return
    for field, expected, got in style_drifts(nvim, theme.styles[key]):
      self.report.add(
        f"{child(child(theme.where, capture), field)}{via}",
        f"{expected}, as nvim's {chain[-1]} ({nvim.origin})",
        show(got),
      )

  def nvim_patterns(self) -> list[Pattern]:
    nvim_text = read_text(self.inputs.nvim_highlights)
    nvim = query_patterns(nvim_text, "nvim queries/fortran/highlights.scm")
    if not EXTENDS_MODELINE.match(nvim_text):
      return nvim
    upstream_text = read_text(self.inputs.nvim_treesitter)
    label = "nvim-treesitter queries/fortran/highlights.scm"
    return [*query_patterns(upstream_text, label), *nvim]

  def check_semantic_tokens_mode(self) -> None:
    self.report.compare(
      "semantic_tokens",
      SEMANTIC_TOKENS_MODE,
      self.settings.get("semantic_tokens", ABSENT),
    )
    for language in (LANGUAGES["fortran"], LANGUAGES["fortran-fixed"]):
      got = get(self.settings, "languages", language, "semantic_tokens")
      if not isinstance(got, Absent):
        path = dotted("languages", language, "semantic_tokens")
        self.report.compare(path, SEMANTIC_TOKENS_MODE, got)

  def check_token_rules(
    self, groups: Mapping[str, str]
  ) -> dict[str, tuple[str, Sequence[str]]]:
    """Each token type's one rule names the theme style of its nvim group,
    after only that style's refinements; -> type: (that style, the rule's)."""
    found = get(self.settings, "global_lsp_settings", "semantic_token_rules")
    rules = [table(r) for r in found] if is_array(found) else []
    self.report.compare(
      f"{self.rules_path}[].token_type",
      sorted(groups),
      sorted(str(r.get("token_type", "<absent>")) for r in rules),
    )
    by_type = {t: r for r in rules if isinstance(t := r.get("token_type"), str)}
    out: dict[str, tuple[str, Sequence[str]]] = {}
    for token_type, group in groups.items():
      style = NVIM_GROUP_STYLES.get(group)
      if style is None:
        self.report.add(f"NVIM_GROUP_STYLES {show(group)}", "a Zed theme style", "none")
        continue
      rule = by_type.get(token_type, {})
      out[token_type] = (style, self.check_rule(token_type, style, rule))
    return out

  def check_rule(
    self, token_type: str, style: str, rule: Mapping[str, object]
  ) -> Sequence[str]:
    path = f"{self.rules_path}[{token_type}]"
    if extra := sorted(rule.keys() - {"token_type", "style"}):
      self.report.add(
        path,
        "only token_type and style (colours from the theme)",
        f"also {show(extra)}",
      )
    names = strings(rule.get("style"))
    if style not in names or not all(
      n.startswith(f"{style}.") for n in names[: names.index(style)]
    ):
      self.report.add(
        f"{path}.style",
        f"{show(style)}, after only {show(style + '.')}* names",
        show(rule.get("style", ABSENT)),
      )
    return names

  def check_token_style(
    self, theme: Theme, token_type: str, style: str, names: Sequence[str]
  ) -> None:
    """The style Zed takes, the first the theme has by exact name
    (editor semantic_tokens.rs convert_token), is nvim's group's. A rule
    without styles is reported once, by check_rule."""
    if not names:
      return
    chosen = next((n for n in names if n in theme.styles), None)
    if chosen is None or not (chosen == style or chosen.startswith(f"{style}.")):
      self.report.add(
        theme.where,
        f"{show(style)} or a {show(style + '.')}* key first in {self.rules_path}[{token_type}].style",
        show(chosen) if chosen is not None else "none",
      )

  def themes(self) -> list[Theme]:
    """The user's own themes, and the installed ones `theme` selects."""
    own = sorted(self.inputs.themes.glob("*.json"))
    found: dict[str, Theme] = {}
    for file in own:
      for theme in theme_list(load_jsonc(file)):
        name = theme.get("name")
        if isinstance(name, str):
          where = f"themes/{file.name}:{dotted(show(name), 'style', 'syntax')}"
          found.setdefault(name, self.theme(name, where, theme))
    installed = sorted(self.inputs.installed.glob("*/themes/*.json"))
    for path, name in selected_themes(self.settings):
      if name in found:
        continue
      theme = find_theme(name, installed)
      if theme is None:
        self.report.add(
          path, "a theme in themes/ or an installed extension", show(name)
        )
        continue
      found[name] = self.theme(name, dotted("theme_overrides", name, "syntax"), theme)
    return list(found.values())

  def theme(self, name: str, where: str, theme: Mapping[str, object]) -> Theme:
    """`theme`'s syntax styles with settings.json's overrides merged in field
    by field (theme_settings ThemeSettings::apply_theme_overrides,
    SyntaxTheme::merge), and its nvim counterpart's @groups."""
    styles = {k: table(v) for k, v in table(get(theme, "style", "syntax")).items()}
    for overrides in (
      get(self.settings, "experimental.theme_overrides", "syntax"),
      get(self.settings, "theme_overrides", name, "syntax"),
    ):
      for key, style in table(overrides).items():
        styles[key] = {**styles.get(key, {}), **table(style)}
    return Theme(name, where, styles, self.nvim_theme(name))

  def nvim_theme(self, name: str) -> Mapping[str, NvimStyle]:
    """The @groups of `name`'s nvim counterpart; empty without one."""
    counterpart = NVIM_THEMES.get(name)
    if counterpart is None:
      return dict[str, NvimStyle]()
    match counterpart.source:
      case "soft-paper":
        groups_path = palette_path = self.inputs.soft_paper
      case "onedarkpro":
        groups_path = self.inputs.colorscheme
        palette_path = self.inputs.onedarkpro_palette
    palette = nvim_palette(read_text(palette_path), palette_path, counterpart.block)
    return nvim_groups(read_text(groups_path), groups_path, palette)


def main() -> int:
  parser = argparse.ArgumentParser(
    description=__doc__.split("\n\n")[0] if __doc__ else None
  )
  parser.add_argument(
    "--helix", type=Path, default=Path.home() / ".config/helix/languages.toml"
  )
  parser.add_argument("--settings", type=Path, default=ZED_DIR / "settings.json")
  parser.add_argument(
    "--extension", type=Path, default=ZED_DIR / "lsp-extension/extension.toml"
  )
  parser.add_argument(
    "--installed",
    type=Path,
    default=Path.home() / ".local/share/zed/extensions/installed",
  )
  nvim = Path.home() / ".config/nvim"
  parser.add_argument(
    "--nvim-treesitter-highlights",
    type=Path,
    default=Path.home()
    / ".local/share/nvim/lazy/nvim-treesitter/queries/fortran/highlights.scm",
  )
  parser.add_argument(
    "--nvim-highlights", type=Path, default=nvim / "queries/fortran/highlights.scm"
  )
  parser.add_argument(
    "--zed-highlights",
    type=Path,
    default=ZED_DIR / "lsp-extension/languages/fortran/highlights.scm",
  )
  parser.add_argument(
    "--semantic-tokens",
    type=Path,
    default=nvim / "lua/andrew/fortran/lsp_semantic_tokens.lua",
  )
  parser.add_argument(
    "--nvim-highlight-lua", type=Path, default=nvim / "lua/andrew/fortran/highlight.lua"
  )
  parser.add_argument("--themes", type=Path, default=ZED_DIR / "themes")
  parser.add_argument(
    "--nvim-soft-paper", type=Path, default=nvim / "lua/andrew/themes/soft-paper.lua"
  )
  parser.add_argument(
    "--nvim-colorscheme", type=Path, default=nvim / "lua/andrew/plugins/colorscheme.lua"
  )
  parser.add_argument(
    "--onedarkpro-palette",
    type=Path,
    default=Path.home()
    / ".local/share/nvim/lazy/onedarkpro.nvim/lua/onedarkpro/themes/onedark.lua",
  )
  args = parser.parse_args()
  try:
    helix = load_helix(args.helix)
    settings = load_jsonc(args.settings)
    extension = load_toml(args.extension)
    extension_languages = load_extension_languages(args.installed)
    report = Mirror(helix, settings, extension, extension_languages).check()
    Colouring(
      report,
      ColouringInputs(
        settings=settings,
        nvim_treesitter=args.nvim_treesitter_highlights,
        nvim_highlights=args.nvim_highlights,
        zed_highlights=args.zed_highlights,
        semantic_tokens=args.semantic_tokens,
        highlight_lua=args.nvim_highlight_lua,
        themes=args.themes,
        installed=args.installed,
        soft_paper=args.nvim_soft_paper,
        colorscheme=args.nvim_colorscheme,
        onedarkpro_palette=args.onedarkpro_palette,
      ),
    ).check()
  except InputError as error:
    print(f"check-lsp-mirror: {error}", file=sys.stderr)
    return 2
  lines = report.lines()
  for line in lines:
    print(line)
  return 1 if lines else 0


if __name__ == "__main__":
  sys.exit(main())
