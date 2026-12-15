#!/usr/bin/env python3
"""Fortran compiler diagnostics as a language server, for Helix, Neovim and omp.

On open and on every save it compiles the file with `-fsyntax-only` and
publishes what the compiler says as LSP diagnostics: the role ty plays for
Python, with fortitude (languages.toml) as the ruff beside it.

The compiler is the first entry of `compilers` (initializationOptions) that
answers `--version`: Intel (`mpiifx`, `ifx`) or GNU (`mpifort` wrapping
gfortran, `gfortran`). An entry is a name on PATH or a path; a leading `~` is
the home directory, since a client that sends its settings as written (Zed)
has no other way to name it. The family the answer names picks the diagnostic
parser and the strictness flags, `flags.gnu` or `flags.intel`; this file adds
only the mechanics (syntax-only, plain output, where module files go). An MPI
wrapper runs the compiler installed beside it, whatever PATH holds.

Project: the nearest directory above the file holding one of ROOT_MARKERS,
found from the file itself; the client's root only when there is none and the
file lies inside it, else the file's own directory. A client's root is
wherever its editor was started (omp: the session directory), which says
nothing about where a project's modules are.

Modules: before compiling a file, every module it USEs that is defined in the
project is compiled first (recursively) into a per-project cache under
~/.cache/helix/fortran-compiler/, unless the cached .mod is newer than its
source. No .mod file is ever written into the project.

Source form: the compiler is told it explicitly (gfortran `-x` with
-ffixed-form / -ffree-form, Intel -fixed / -free with -Tf), since both pass a
suffix they do not know (.f77, .f18) to the linker, compile nothing and
report no error. Fixed form for FIXED_SUFFIXES or the languageId
`fortran_fixed`, free otherwise; an uppercase suffix, or .fpp, is
preprocessed. A driver message that the file was not compiled is an error.

Only diagnostics located in the compiled file are published; the hundreds of
warnings an INCLUDEd mpif.h or common.h produces stay out of the buffer. Each
publish carries the version of the text compiled, and is published only when
that version is known: the file read the same before and after the compile,
and that text is the one the client last sent whole, at didOpen (its version)
or at didSave (includeText; the client's latest didChange version). A restored
unsaved buffer (Zed reopens them) or a file saved again during the compile is
not published: the next didSave compiles and stamps the text it saved. Line
endings, a byte order mark and one final newline are not compared; they move
no position. The document sync is incremental only so that clients send their
versions; the changes themselves are not read.

Run: python3 fortran-compiler.py   (stdio; Helix starts it from languages.toml)
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, cast
from urllib.parse import unquote, urlparse

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type JsonObject = dict[str, Json]

NAME = "fortran-compiler"
DEFAULT_COMPILERS = ["mpiifx", "mpifort", "gfortran"]
COMPILE_TIMEOUT_S = 60
CACHE_ROOT = (
  Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "helix" / NAME
)

# Compared lowercase: the files scanned for module definitions.
FORTRAN_SUFFIXES = {
  ".f",
  ".for",
  ".ftn",
  ".f77",
  ".fpp",
  ".f90",
  ".f95",
  ".f03",
  ".f08",
  ".f18",
}
# gfortran's fixed-form suffixes (Intel's too, which lack .f77), compared
# lowercase; every other suffix is free form.
FIXED_SUFFIXES = {".f", ".for", ".ftn", ".f77", ".fpp"}
FIXED_LANGUAGE_ID = "fortran_fixed"
# languages.toml `roots` for Fortran, Helix's implicit .git, and fpm's manifest.
ROOT_MARKERS = (".fortls", "code", "fpm.toml", ".git")
TEXT_DOCUMENT_SYNC_INCREMENTAL = 2
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "target"}
MAX_SCAN_DEPTH = 8
MAX_SCAN_FILES = 20_000
MAX_CONTINUATION_LINES = 40

SEVERITY_ERROR, SEVERITY_WARNING, SEVERITY_INFO = 1, 2, 3
TAG_UNNECESSARY = 1
UNUSED_CODES = {
  "-Wunused-variable",
  "-Wunused-parameter",
  "-Wunused-dummy-argument",
  "-Wunused-label",
  "-Wunused-function",
}

# A file that INCLUDEs mpif.h calls every MPI routine without an interface, so
# -Wimplicit-procedure fires on each MPI call. fortitude's OB201
# (deprecated-mpi-include) reports the cause once, and `use mpi` clears both;
# those calls are not reported a second time here.
MPIF_INCLUDE = re.compile(
  r"^\s*include\s*['\"]mpif\.h['\"]", re.IGNORECASE | re.MULTILINE
)
MPI_IMPLICIT_PROCEDURE = re.compile(r"'p?mpi_\w+'", re.IGNORECASE)

MODULE_DEF = re.compile(
  r"^\s*module\s+(?!procedure\b|function\b|subroutine\b|pure\b|elemental\b|impure\b|recursive\b)([a-z_]\w*)\s*(?:!.*)?$",
  re.IGNORECASE | re.MULTILINE,
)
MODULE_USE = re.compile(
  r"^\s*use\b\s*(?:,\s*(intrinsic|non_intrinsic)\s*)?(?:::)?\s*([a-z_]\w*)",
  re.IGNORECASE | re.MULTILINE,
)
SUBMODULE_PARENT = re.compile(
  r"^\s*submodule\s*\(\s*([a-z_]\w*)", re.IGNORECASE | re.MULTILINE
)

GNU_DIAG = re.compile(r"^(.*?):(\d+):(\d+): (Fatal Error|Error|Warning|Note): (.*)$")
# A message about the whole run (`f951: Fatal Error: Cannot open file`,
# `gfortran: warning: x: linker input file unused`).
GNU_GLOBAL = re.compile(
  r"^(?:\S*gfortran|f951|mpifort|mpif90)\S*: (fatal error|error|warning): (.*)$",
  re.IGNORECASE,
)
GNU_CODE = re.compile(r"\s*\[-W(?:error=)?([^\]]+)\]$")
INTEL_DIAG = re.compile(
  r"^(.*)\((\d+)\): (catastrophic error|error|warning|remark)(?: #(\d+))?: (.*)$"
)
INTEL_CARET = re.compile(r"^(-*)\^$")
INTEL_GLOBAL = re.compile(
  r"^\S*(?:ifx|ifort|mpiifx|mpiifort)\S*: (?:command line )?(catastrophic error|error|warning)[^:]*: (.*)$"
)
# The driver handed the file on instead of compiling it: gfortran's "linker
# input file unused", clang-style "input unused", ifort's "no action
# performed". The run's silence would be a false clean.
NOT_COMPILED = re.compile(
  r"linker input|input unused|no action performed", re.IGNORECASE
)
LOCATION_MARKER = re.compile(r"^\(\d+\)$")
IDENT = re.compile(r"[A-Za-z0-9_]+")
# gfortran quotes a name as 'name'; Intel ends the message with [NAME].
QUOTED_NAME = re.compile(r"'([A-Za-z_]\w*)'|\[([A-Za-z_]\w*)\]\s*$")


def log(message: str) -> None:
  print(f"{NAME}: {message}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# JSON-RPC over stdio
# ---------------------------------------------------------------------------


class Connection:
  def __init__(self) -> None:
    self._in: BinaryIO = sys.stdin.buffer
    self._out: BinaryIO = sys.stdout.buffer
    self._lock: threading.Lock = threading.Lock()

  def read(self) -> JsonObject | None:
    length: int | None = None
    while line := self._in.readline():
      line = line.strip()
      if not line:
        break
      name, _, value = line.partition(b":")
      if name.lower() == b"content-length":
        length = int(value)
    if length is None:
      return None
    message = cast("Json", json.loads(self._in.read(length)))
    return as_object(message)

  def send(self, message: JsonObject) -> None:
    body = json.dumps(message, separators=(",", ":")).encode()
    with self._lock:
      _ = self._out.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
      self._out.flush()

  def notify(self, method: str, params: JsonObject) -> None:
    self.send({"jsonrpc": "2.0", "method": method, "params": params})

  def reply(
    self,
    request_id: int | str | None,
    result: Json = None,
    error: JsonObject | None = None,
  ) -> None:
    message: JsonObject = {"jsonrpc": "2.0", "id": request_id}
    if error is None:
      message["result"] = result
    else:
      message["error"] = error
    self.send(message)


# ---------------------------------------------------------------------------
# Compiler choice
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceForm:
  fixed: bool
  preprocessed: bool


def source_form(path: Path, language_id: str | None) -> SourceForm:
  """The form the client's language (`fortran_fixed`) or the suffix names."""
  suffix = path.suffix
  lower = suffix.lower()
  return SourceForm(
    fixed=language_id == FIXED_LANGUAGE_ID or lower in FIXED_SUFFIXES,
    preprocessed=suffix != lower or lower == ".fpp",
  )


@dataclass(frozen=True)
class Compiler:
  path: str
  family: str  # "gnu" | "intel"
  version: str

  def label(self) -> str:
    return f"{Path(self.path).name} ({self.version})"

  def mechanics(self, cache: Path) -> list[str]:
    if self.family == "gnu":
      return [
        "-fsyntax-only",
        "-fdiagnostics-plain-output",
        f"-J{cache}",
        f"-I{cache}",
      ]
    return ["-syntax-only", "-module", str(cache), f"-I{cache}"]

  def source(self, path: Path, form: SourceForm) -> list[str]:
    """`path` as a Fortran source of `form`, whatever its suffix."""
    if self.family == "gnu":
      language = "f77" if form.fixed else "f95"
      return [
        "-x",
        f"{language}-cpp-input" if form.preprocessed else language,
        "-ffixed-form" if form.fixed else "-ffree-form",
        str(path),
      ]
    # Not verified here (no Intel compiler): -Tf compiles a file of any suffix
    # as Fortran, -fixed / -free and -fpp as documented for ifx 2026.
    fpp = ["-fpp"] if form.preprocessed else []
    return ["-fixed" if form.fixed else "-free", *fpp, "-Tf", str(path)]


def probe(name: str) -> Compiler | None:
  path = shutil.which(os.path.expanduser(name))
  if path is None:
    return None
  try:
    result = subprocess.run(
      [path, "--version"],
      check=False,
      capture_output=True,
      text=True,
      timeout=15,
      env=compiler_env(path),
    )
  except (OSError, subprocess.TimeoutExpired):
    return None
  output = result.stdout + result.stderr
  if result.returncode != 0:
    log(f"{name} at {path} does not run (exit {result.returncode}); skipped")
    return None
  first = output.strip().splitlines()[0] if output.strip() else name
  if "GNU Fortran" in output:
    return Compiler(path, "gnu", first)
  if "ifx" in output.lower() or "intel" in output.lower():
    return Compiler(path, "intel", first)
  log(f"{name} at {path} is neither GNU nor Intel Fortran ({first!r}); skipped")
  return None


def compiler_env(path: str) -> dict[str, str]:
  # The parsers match the compilers' English output. An MPI wrapper runs its
  # compiler by bare name: the one installed beside it is the one it was built
  # for (conda's mpifort -> x86_64-conda-linux-gnu-gfortran, /usr/bin/mpifort
  # -> /usr/bin/gfortran), so its directory goes first on PATH.
  search = os.pathsep.join([str(Path(path).parent), os.environ.get("PATH", "")])
  return {**os.environ, "LC_ALL": "C", "LANG": "C", "PATH": search}


def project_root(target: Path, fallback: Path) -> Path:
  """The nearest directory above `target` with a root marker.

  Without one: `fallback` (the client's root) when `target` lies inside it,
  else the target's own directory, never a broad ancestor to scan.
  """
  for directory in target.parents:
    if any((directory / marker).exists() for marker in ROOT_MARKERS):
      return directory
  return fallback if target.is_relative_to(fallback) else target.parent


# ---------------------------------------------------------------------------
# Project module index
# ---------------------------------------------------------------------------


class ModuleIndex:
  """Module name (lowercase) -> the project file that defines it."""

  def __init__(self, root: Path) -> None:
    self.root = root
    self.defined_in: dict[str, Path] = {}
    self._scan()

  def _scan(self) -> None:
    seen = 0
    stack = [(self.root, 0)]
    while stack and seen < MAX_SCAN_FILES:
      directory, depth = stack.pop()
      try:
        entries = list(os.scandir(directory))
      except OSError:
        continue
      for entry in entries:
        if entry.name.startswith(".") or entry.name in SKIP_DIRS:
          continue
        if entry.is_dir(follow_symlinks=False):
          if depth < MAX_SCAN_DEPTH:
            stack.append((Path(entry.path), depth + 1))
        elif Path(entry.name).suffix.lower() in FORTRAN_SUFFIXES:
          seen += 1
          self.update(Path(entry.path), read_text(Path(entry.path)))

  def update(self, path: Path, text: str) -> None:
    for name, owner in list(self.defined_in.items()):
      if owner == path:
        del self.defined_in[name]
    for match in MODULE_DEF.finditer(text):
      self.defined_in[match.group(1).lower()] = path


def read_text(path: Path) -> str:
  try:
    return path.read_bytes().decode("utf-8", errors="replace")
  except OSError:
    return ""


def used_modules(text: str) -> list[str]:
  names = [
    m.group(2).lower()
    for m in MODULE_USE.finditer(text)
    if (m.group(1) or "").lower() != "intrinsic"
  ]
  names += [m.group(1).lower() for m in SUBMODULE_PARENT.finditer(text)]
  return list(dict.fromkeys(names))


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Checked:
  """A compile's diagnostics and the file's text, read before the compile."""

  text: str
  diagnostics: list[Json]


@dataclass(frozen=True)
class Sent:
  """A document version and its whole text, as the client sent them."""

  version: int
  text: str


def comparable(text: str) -> str:
  """`text` without what moves no position: CRLF line ends, a byte order mark
  and one final newline. Zed sends LF text for a CRLF file; nvim sends a buffer
  without 'eol' unterminated, though 'fixeol' writes the newline."""
  return text.removeprefix("\ufeff").replace("\r\n", "\n").removesuffix("\n")


@dataclass
class Finding:
  line: int  # 0-based
  column: int  # 0-based character column; -1 = whole line
  severity: int
  message: str
  code: str | None


def run_finding(severity: str, message: str) -> Finding:
  """A message about the whole run, on the first line: an error unless it is a
  warning that does not say the file went uncompiled."""
  error = severity.lower() != "warning" or NOT_COMPILED.search(message) is not None
  return Finding(
    0, -1, SEVERITY_ERROR if error else SEVERITY_WARNING, f"compiler: {message}", None
  )


def parse_gnu(output: str, target: Path) -> list[Finding]:
  findings: list[Finding] = []
  for raw in output.splitlines():
    match = GNU_DIAG.match(raw)
    if match is None:
      glob = GNU_GLOBAL.match(raw)
      if glob:
        findings.append(run_finding(glob.group(1), glob.group(2)))
      continue
    file, line, column, severity, message = match.groups()
    if not same_file(file, target) or LOCATION_MARKER.match(message):
      continue
    code = None
    code_match = GNU_CODE.search(message)
    if code_match:
      code = f"-W{code_match.group(1)}"
      message = message[: code_match.start()]
    findings.append(
      Finding(
        int(line) - 1,
        int(column) - 1 if int(column) > 0 else -1,
        {"Warning": SEVERITY_WARNING, "Note": SEVERITY_INFO}.get(
          severity, SEVERITY_ERROR
        ),
        message,
        code,
      )
    )
  return findings


def parse_intel(output: str, target: Path) -> list[Finding]:
  findings: list[Finding] = []
  lines = output.splitlines()
  for i, raw in enumerate(lines):
    match = INTEL_DIAG.match(raw)
    if match is None:
      glob = INTEL_GLOBAL.match(raw)
      if glob:
        findings.append(run_finding(glob.group(1), glob.group(2)))
      continue
    file, line, severity, number, message = match.groups()
    if not same_file(file, target):
      continue
    column = -1
    for follow in lines[i + 1 : i + 3]:
      caret = INTEL_CARET.match(follow)
      if caret:
        column = len(caret.group(1))
        break
    findings.append(
      Finding(
        int(line) - 1,
        column,
        {"warning": SEVERITY_WARNING, "remark": SEVERITY_INFO}.get(
          severity, SEVERITY_ERROR
        ),
        message.strip(),
        f"#{number}" if number else None,
      )
    )
  return findings


def is_mpif_implicit_call(finding: Finding) -> bool:
  return finding.code == "-Wimplicit-procedure" and bool(
    MPI_IMPLICIT_PROCEDURE.search(finding.message)
  )


def same_file(reported: str, target: Path) -> bool:
  if reported == str(target):
    return True
  try:
    return Path(reported).resolve() == target.resolve()
  except OSError:
    return False


class Positions:
  """Character columns to the client's position encoding."""

  def __init__(self, encoding: str) -> None:
    self.encoding = encoding

  def offset(self, line: str, char: int) -> int:
    if self.encoding == "utf-32":
      return char
    if self.encoding == "utf-8":
      return len(line[:char].encode("utf-8"))
    return len(line[:char].encode("utf-16-le")) // 2


def locate(finding: Finding, lines: list[str]) -> tuple[int, int, int]:
  """The line and character range a finding underlines.

  The compiler's position is a point, often on the blank before an expression
  or at the end of a statement continued over several lines. A name the
  message quotes ('reprot') is underlined where it occurs nearest that point,
  on the reported line or the lines it continues; otherwise the token at or
  after the point; otherwise the whole line.
  """
  line = min(max(finding.line, 0), max(len(lines) - 1, 0))
  quoted = QUOTED_NAME.search(finding.message)
  if quoted and lines:
    name = quoted.group(1) or quoted.group(2)
    pattern = re.compile(rf"\b{re.escape(name)}\b", re.IGNORECASE)
    candidate = line
    while candidate >= 0 and line - candidate <= MAX_CONTINUATION_LINES:
      occurrences = list(pattern.finditer(lines[candidate]))
      if occurrences:
        column = finding.column if candidate == line else len(lines[candidate])
        nearest = min(occurrences, key=lambda m: abs(m.start() - column))
        return candidate, nearest.start(), nearest.end()
      candidate -= 1
      if candidate < 0 or not lines[candidate].rstrip().endswith("&"):
        break
  text = lines[line] if lines else ""
  start = finding.column
  if start >= 0:
    while start < len(text) and text[start].isspace():
      start += 1
  if start < 0 or start >= len(text):
    return line, len(text) - len(text.lstrip()), len(text.rstrip())
  word = IDENT.match(text, start)
  return line, start, word.end() if word else start + 1


def to_lsp(
  finding: Finding, source_lines: list[str], positions: Positions, source: str
) -> Json:
  line, start, end = locate(finding, source_lines)
  text = source_lines[line] if source_lines else ""
  diagnostic: JsonObject = {
    "range": {
      "start": {
        "line": line,
        "character": positions.offset(text, start),
      },
      "end": {
        "line": line,
        "character": positions.offset(text, end),
      },
    },
    "severity": finding.severity,
    "source": source,
    "message": finding.message,
  }
  if finding.code:
    diagnostic["code"] = finding.code
    if finding.code in UNUSED_CODES:
      diagnostic["tags"] = [TAG_UNNECESSARY]
  return diagnostic


# ---------------------------------------------------------------------------
# One project, one compiler
# ---------------------------------------------------------------------------


class Project:
  """Compiles files of one project root with one compiler into one module cache."""

  def __init__(
    self, root: Path, compiler: Compiler, flags: list[str], positions: Positions
  ) -> None:
    self.root: Path = root
    self.compiler: Compiler = compiler
    self.flags: list[str] = flags
    self.positions: Positions = positions
    key = f"{root}\0{compiler.path}\0{compiler.version}"
    self.cache: Path = CACHE_ROOT / hashlib.sha1(key.encode()).hexdigest()[:16]
    self.cache.mkdir(parents=True, exist_ok=True)
    self._index: ModuleIndex | None = None

  @property
  def index(self) -> ModuleIndex:
    if self._index is None:
      self._index = ModuleIndex(self.root)
    return self._index

  def check(self, target: Path, language_id: str | None) -> Checked | None:
    """The compiler's diagnostics for `target`, opened as `language_id`, or
    None when it did not finish."""
    text = read_text(target)
    self.index.update(target, text)
    self.build_dependencies(text, {target})
    output = self.compile(target, source_form(target, language_id))
    if output is None:
      return None
    parse = parse_gnu if self.compiler.family == "gnu" else parse_intel
    findings = parse(output, target)
    if MPIF_INCLUDE.search(text):
      findings = [f for f in findings if not is_mpif_implicit_call(f)]
    lines = text.splitlines()
    source = Path(self.compiler.path).name
    return Checked(text, [to_lsp(f, lines, self.positions, source) for f in findings])

  def build_dependencies(self, text: str, visiting: set[Path]) -> None:
    """Compile the project modules `text` uses whose cached .mod is missing or stale."""
    for name in used_modules(text):
      source = self.index.defined_in.get(name)
      if source is None or source in visiting or not source.exists():
        continue
      module_file = self.cache / f"{name}.mod"
      if module_file.exists() and module_file.stat().st_mtime >= source.stat().st_mtime:
        continue
      visiting.add(source)
      self.build_dependencies(read_text(source), visiting)
      _ = self.compile(source, source_form(source, None))

  def compile(self, path: Path, form: SourceForm) -> str | None:
    command = [
      self.compiler.path,
      *self.compiler.mechanics(self.cache),
      *self.flags,
      f"-I{path.parent}",
      f"-I{self.root}",
      *self.compiler.source(path, form),
    ]
    try:
      result = subprocess.run(
        command,
        cwd=self.cache,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=COMPILE_TIMEOUT_S,
        env=compiler_env(self.compiler.path),
        check=False,
      )
    except subprocess.TimeoutExpired:
      log(f"{path} took over {COMPILE_TIMEOUT_S}s; skipped")
      return None
    return result.stdout + result.stderr


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------


class Server:
  def __init__(self) -> None:
    self.conn: Connection = Connection()
    self.compiler: Compiler | None = None
    self.flags: list[str] = []
    self.positions: Positions = Positions("utf-16")
    self.client_root: Path = Path.cwd()
    # By project root; created and used by the worker thread alone.
    self.projects: dict[Path, Project] = {}
    self.open_uris: set[str] = set()
    # The version of each open document as the client last sent it, and the
    # last version whose whole text it sent (didOpen, didSave), comparable().
    self.versions: dict[str, int] = {}
    self.sent: dict[str, Sent] = {}
    # Each open document's languageId (`fortran_fixed` names fixed form).
    self.language_ids: dict[str, str] = {}
    self.pending: queue.Queue[str | None] = queue.Queue()
    self.queued: set[str] = set()
    self.queued_lock: threading.Lock = threading.Lock()

  # -- lifecycle --------------------------------------------------------

  def initialize(self, params: JsonObject) -> JsonObject:
    options = as_object(params.get("initializationOptions"))
    folders = params.get("workspaceFolders")
    first_folder = (
      as_object(folders[0]) if isinstance(folders, list) and folders else {}
    )
    root_uri = as_str(params.get("rootUri")) or as_str(first_folder.get("uri"))
    if root_uri:
      self.client_root = uri_to_path(root_uri)
    general = as_object(as_object(params.get("capabilities")).get("general"))
    encodings = as_strings(general.get("positionEncodings"))
    encoding = next((e for e in ("utf-32", "utf-8") if e in encodings), "utf-16")
    self.positions = Positions(encoding)

    names = as_strings(options.get("compilers")) or DEFAULT_COMPILERS
    self.compiler = next((c for c in map(probe, names) if c is not None), None)
    if self.compiler is None:
      log(f"no Fortran compiler found (tried {', '.join(names)})")
    else:
      self.flags = as_strings(as_object(options.get("flags")).get(self.compiler.family))
      log(
        f"{self.compiler.label()}, flags {self.flags}, client root {self.client_root}"
      )
      threading.Thread(target=self.worker, daemon=True).start()
    return {
      "capabilities": {
        "positionEncoding": encoding,
        "textDocumentSync": {
          "openClose": True,
          "change": TEXT_DOCUMENT_SYNC_INCREMENTAL,
          "save": {"includeText": True},
        },
      },
      "serverInfo": {"name": NAME},
    }

  def initialized(self) -> None:
    if self.compiler is None:
      self.conn.notify(
        "window/showMessage",
        {
          "type": 2,
          "message": f"{NAME}: no Fortran compiler found; Fortran files are not compiled",
        },
      )
    else:
      label = self.compiler.label()
      self.conn.notify("window/logMessage", {"type": 3, "message": f"{NAME}: {label}"})

  # -- work queue -------------------------------------------------------

  def schedule(self, uri: str) -> None:
    if self.compiler is None:
      return
    with self.queued_lock:
      if uri in self.queued:
        return
      self.queued.add(uri)
    self.pending.put(uri)

  def project_for(self, target: Path) -> Project:
    assert self.compiler is not None
    root = project_root(target, self.client_root)
    project = self.projects.get(root)
    if project is None:
      project = Project(root, self.compiler, self.flags, self.positions)
      self.projects[root] = project
      log(f"project {root}, cache {project.cache}")
    return project

  def worker(self) -> None:
    while (uri := self.pending.get()) is not None:
      with self.queued_lock:
        self.queued.discard(uri)
      if uri in self.open_uris:
        self.check(uri)

  def check(self, uri: str) -> None:
    """Compile `uri`'s file; publish its diagnostics, stamped, when the text
    compiled is the text of the version the client last sent whole."""
    target = uri_to_path(uri)
    try:
      checked = self.project_for(target).check(target, self.language_ids.get(uri))
    except Exception as error:  # noqa: BLE001 -- one bad file must not stop the server
      log(f"checking {uri} failed: {error!r}")
      return
    if checked is None or uri not in self.open_uris:
      return
    if read_text(target) != checked.text:
      log(f"{target} changed while it compiled; its next save is checked")
      return
    sent = self.sent.get(uri)
    if sent is None or sent.text != comparable(checked.text):
      log(f"{target} on disk is not the text the client last sent; not published")
      return
    self.conn.notify(
      "textDocument/publishDiagnostics",
      {"uri": uri, "diagnostics": checked.diagnostics, "version": sent.version},
    )

  # -- dispatch ---------------------------------------------------------

  def track_document(self, uri: str, params: JsonObject) -> None:
    document = as_object(params.get("textDocument"))
    version = document.get("version")
    if isinstance(version, int):
      self.versions[uri] = version
    language_id = as_str(document.get("languageId"))
    if language_id is not None:
      self.language_ids[uri] = language_id

  def track_text(self, uri: str, params: JsonObject) -> None:
    """Note the whole text a didOpen (textDocument.text) or didSave (text)
    carries as the text of the document's latest version."""
    text = as_str(params.get("text"))
    if text is None:
      text = as_str(as_object(params.get("textDocument")).get("text"))
    version = self.versions.get(uri)
    if text is not None and version is not None:
      self.sent[uri] = Sent(version, comparable(text))

  def serve(self) -> None:
    while (message := self.conn.read()) is not None:
      method = as_str(message.get("method"))
      params = as_object(message.get("params"))
      raw_id = message.get("id")
      request_id = raw_id if isinstance(raw_id, (int, str)) else None
      uri = as_str(as_object(params.get("textDocument")).get("uri"))
      if method == "initialize":
        self.conn.reply(request_id, self.initialize(params))
      elif method == "initialized":
        self.initialized()
      elif method == "shutdown":
        self.conn.reply(request_id, None)
      elif method == "exit":
        break
      elif method == "textDocument/didChange" and uri:
        self.track_document(uri, params)
      elif method in ("textDocument/didOpen", "textDocument/didSave") and uri:
        self.track_document(uri, params)
        self.track_text(uri, params)
        self.open_uris.add(uri)
        self.schedule(uri)
      elif method == "textDocument/didClose" and uri:
        self.open_uris.discard(uri)
        _ = self.versions.pop(uri, None)
        _ = self.sent.pop(uri, None)
        _ = self.language_ids.pop(uri, None)
        self.conn.notify(
          "textDocument/publishDiagnostics", {"uri": uri, "diagnostics": []}
        )
      elif request_id is not None and method is not None:
        self.conn.reply(
          request_id,
          error={"code": -32601, "message": f"{method} is not supported"},
        )
    self.pending.put(None)


def uri_to_path(uri: str) -> Path:
  return Path(unquote(urlparse(uri).path))


def as_object(value: Json) -> JsonObject:
  return value if isinstance(value, dict) else {}


def as_str(value: Json) -> str | None:
  return value if isinstance(value, str) else None


def as_strings(value: Json) -> list[str]:
  return (
    [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
  )


if __name__ == "__main__":
  Server().serve()
