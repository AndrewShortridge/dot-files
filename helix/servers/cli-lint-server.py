#!/usr/bin/env python3
"""A command-line linter as a language server: lint the open buffer's text.

For a linter that has no language server of its own (luacheck), since Helix and
omp only take diagnostics from a language server. The client sends the whole
text on every change (full sync). On didOpen, didChange and didSave the linter
runs on that text, fed on stdin, from the file's directory (so it finds the
project's config file above it, or else its user-level one; from the nearest
existing ancestor when that directory is gone, which holds no config file to
miss); the output is parsed one finding per line with `--pattern` and
published as LSP diagnostics with `source`, `code` and the version of the text
that was linted. A lint whose text was superseded while it ran is not
published: the newer text is linted next. Changes made while a lint runs are
coalesced into one more lint.

--pattern is a Python regular expression with named groups:
  line     1-based line (required)          message  the text (required)
  col      1-based first column             end_col  1-based last column, inclusive
  code     the rule code (`W311`)           severity error|warning|info|note|hint
  file     the path the finding is in; lines naming another file are dropped
Without `severity`, a code matching --error-code is an error, anything else a
warning. --skip-code drops findings another server already reports (a syntax
error the language's own server shows). --columns names the linter's column
unit, converted to the client's position encoding: `bytes` of UTF-8 (most
C-based tools) or `chars`, Unicode code points (luacheck 1.2).

The linter is LINTER ARG..., with `{file}` replaced by the file's absolute path
(for an option naming the file the stdin text belongs to, e.g. luacheck's
`--filename {file} -`). Its exit status is ignored: linters exit non-zero when
they find something. On `exit` a running lint is killed; the server exits 0
after `shutdown`, else 1 (LSP).

Run: cli-lint-server.py --source NAME --pattern REGEX [--error-code REGEX]
       [--skip-code REGEX] --columns bytes|chars -- LINTER [ARG ...]
     (stdio; Helix starts it from languages.toml)
"""

from __future__ import annotations

import argparse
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

NAME = "cli-lint-server"
LINT_TIMEOUT_S = 30
# LSP's line ends; str.splitlines() also splits on \v, \f, U+2028 ... .
LINE_BREAK = re.compile(r"\r\n?|\n")
SEVERITY_ERROR, SEVERITY_WARNING, SEVERITY_INFO, SEVERITY_HINT = 1, 2, 3, 4
SEVERITY_WORDS = {
  "error": SEVERITY_ERROR,
  "fatal": SEVERITY_ERROR,
  "warning": SEVERITY_WARNING,
  "warn": SEVERITY_WARNING,
  "info": SEVERITY_INFO,
  "information": SEVERITY_INFO,
  "note": SEVERITY_INFO,
  "hint": SEVERITY_HINT,
  "style": SEVERITY_HINT,
}


def log(message: str) -> None:
  print(f"{NAME}: {message}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Linter:
  source: str
  command: list[str]
  pattern: re.Pattern[str]
  error_code: re.Pattern[str] | None
  skip_code: re.Pattern[str] | None
  byte_columns: bool

  def argv(self, path: Path) -> list[str]:
    return [arg.replace("{file}", str(path)) for arg in self.command]


def parse_args(argv: list[str]) -> Linter:
  parser = argparse.ArgumentParser(
    prog=NAME, description="A command-line linter as a language server."
  )
  _ = parser.add_argument("--source", required=True)
  _ = parser.add_argument("--pattern", required=True)
  _ = parser.add_argument("--error-code")
  _ = parser.add_argument("--skip-code")
  _ = parser.add_argument("--columns", choices=("bytes", "chars"), required=True)
  if "--" not in argv or argv.index("--") == len(argv) - 1:
    parser.error("the linter command goes after `--`")
  split = argv.index("--")
  options = parser.parse_args(argv[:split])
  pattern = re.compile(cast("str", options.pattern))
  missing = {"line", "message"} - set(pattern.groupindex)
  if missing:
    parser.error(f"--pattern needs the named groups {sorted(missing)}")
  error_code = cast("str | None", options.error_code)
  skip_code = cast("str | None", options.skip_code)
  return Linter(
    source=cast("str", options.source),
    command=argv[split + 1 :],
    pattern=pattern,
    error_code=re.compile(error_code) if error_code else None,
    skip_code=re.compile(skip_code) if skip_code else None,
    byte_columns=cast("str", options.columns) == "bytes",
  )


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
# Diagnostics
# ---------------------------------------------------------------------------


class Positions:
  """Linter columns to the client's position encoding."""

  def __init__(self, encoding: str, byte_columns: bool) -> None:
    self.encoding: str = encoding
    self.byte_columns: bool = byte_columns

  def offset(self, line: str, column: int) -> int:
    """`column` (0-based, in the linter's unit) as an offset in `line`."""
    prefix = (
      line.encode()[:column].decode(errors="ignore")
      if self.byte_columns
      else line[:column]
    )
    if self.encoding == "utf-32":
      return len(prefix)
    if self.encoding == "utf-8":
      return len(prefix.encode())
    return len(prefix.encode("utf-16-le")) // 2


def nearest_directory(path: Path) -> Path:
  """`path`, or its nearest ancestor that exists: a deleted directory holds no
  config file, so the linter finds the same one from there."""
  while not path.is_dir() and path != path.parent:
    path = path.parent
  return path


def same_file(reported: str, cwd: Path, target: Path) -> bool:
  """Whether `reported` (relative to the linter's `cwd`) names `target`, the
  resolved buffer path: a path through a symlink names its target."""
  return (cwd / reported).resolve() == target


def to_diagnostic(
  match: re.Match[str], linter: Linter, lines: list[str], positions: Positions
) -> JsonObject:
  groups = match.groupdict()
  line = min(max(int(groups["line"]) - 1, 0), max(len(lines) - 1, 0))
  text = lines[line] if lines else ""
  width = len(text.encode()) if positions.byte_columns else len(text)
  col, end_col = groups.get("col"), groups.get("end_col")
  if col is None:
    start, end = 0, width
  else:
    start = max(int(col) - 1, 0)
    end = max(int(end_col), start + 1) if end_col is not None else start + 1
  code = groups.get("code")
  word = (groups.get("severity") or "").lower()
  if word in SEVERITY_WORDS:
    severity = SEVERITY_WORDS[word]
  elif code is not None and linter.error_code and linter.error_code.search(code):
    severity = SEVERITY_ERROR
  else:
    severity = SEVERITY_WARNING
  diagnostic: JsonObject = {
    "range": {
      "start": {"line": line, "character": positions.offset(text, start)},
      "end": {"line": line, "character": positions.offset(text, end)},
    },
    "severity": severity,
    "source": linter.source,
    "message": groups["message"].strip(),
  }
  if code is not None:
    diagnostic["code"] = code
  return diagnostic


class Runner:
  """Runs the linter on the worker thread; `stop`, from the reader thread at
  `exit`, kills a running lint so the server need not wait it out."""

  def __init__(self, linter: Linter) -> None:
    self.linter: Linter = linter
    self._lock: threading.Lock = threading.Lock()
    self._process: subprocess.Popen[str] | None = None
    self._stopped: bool = False

  def output(self, path: Path, cwd: Path, text: str) -> str | None:
    """The linter's output for `text`, the buffer of `path`, or None when it
    did not finish."""
    process = self._start(path, cwd)
    if process is None:
      return None
    try:
      stdout, stderr = process.communicate(text, timeout=LINT_TIMEOUT_S)
    except subprocess.TimeoutExpired:
      process.kill()
      _ = process.communicate()
      log(f"{path} took over {LINT_TIMEOUT_S}s; skipped")
      return None
    finally:
      with self._lock:
        self._process = None
    return None if self._stopped else stdout + stderr

  def _start(self, path: Path, cwd: Path) -> subprocess.Popen[str] | None:
    with self._lock:
      if self._stopped:
        return None
      try:
        process = subprocess.Popen(
          self.linter.argv(path),
          cwd=cwd,
          stdin=subprocess.PIPE,
          stdout=subprocess.PIPE,
          stderr=subprocess.PIPE,
          text=True,
          encoding="utf-8",
          errors="replace",
        )
      except OSError as error:
        log(f"cannot run {self.linter.command[0]} for {path} in {cwd}: {error}")
        return None
      self._process = process
      return process

  def stop(self) -> None:
    with self._lock:
      self._stopped = True
      if self._process is not None:
        self._process.kill()


def parse(
  linter: Linter, path: Path, cwd: Path, output: str, text: str, positions: Positions
) -> list[Json]:
  """The diagnostics in the linter's `output` for `text`, the buffer of `path`."""
  target = path.resolve()
  lines = LINE_BREAK.split(text)
  diagnostics: list[Json] = []
  for output_line in output.splitlines():
    match = linter.pattern.match(output_line)
    if match is None:
      continue
    groups = match.groupdict()
    reported = groups.get("file")
    if reported is not None and not same_file(reported, cwd, target):
      continue
    code = groups.get("code")
    if code is not None and linter.skip_code and linter.skip_code.search(code):
      continue
    diagnostics.append(to_diagnostic(match, linter, lines, positions))
  return diagnostics


@dataclass(frozen=True)
class Document:
  """An open buffer: replaced whole on every change, so a reader gets a
  consistent version and text without a lock."""

  version: int | None
  text: str


# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------


class Server:
  def __init__(self, linter: Linter) -> None:
    self.linter: Linter = linter
    self.runner: Runner = Runner(linter)
    self.conn: Connection = Connection()
    self.positions: Positions = Positions("utf-16", linter.byte_columns)
    self.documents: dict[str, Document] = {}
    self.pending: queue.Queue[str | None] = queue.Queue()
    self.queued: set[str] = set()
    self.queued_lock: threading.Lock = threading.Lock()
    self.found: bool = shutil.which(linter.command[0]) is not None

  # -- lifecycle --------------------------------------------------------

  def initialize(self, params: JsonObject) -> JsonObject:
    general = as_object(as_object(params.get("capabilities")).get("general"))
    encodings = as_strings(general.get("positionEncodings"))
    encoding = next((e for e in ("utf-32", "utf-8") if e in encodings), "utf-16")
    self.positions = Positions(encoding, self.linter.byte_columns)
    log(f"{self.linter.source}: {' '.join(self.linter.command)}")
    if self.found:
      threading.Thread(target=self.worker, daemon=True).start()
    return {
      "capabilities": {
        "positionEncoding": encoding,
        "textDocumentSync": {
          "openClose": True,
          "change": 1,
          "save": {"includeText": False},
        },
      },
      "serverInfo": {"name": f"{NAME} ({self.linter.source})"},
    }

  def initialized(self) -> None:
    if not self.found:
      self.conn.notify(
        "window/showMessage",
        {
          "type": 2,
          "message": f"{NAME}: {self.linter.command[0]} not found; {self.linter.source} does not run",
        },
      )

  # -- work queue -------------------------------------------------------

  def schedule(self, uri: str) -> None:
    if not self.found:
      return
    with self.queued_lock:
      if uri in self.queued:
        return
      self.queued.add(uri)
    self.pending.put(uri)

  def worker(self) -> None:
    while (uri := self.pending.get()) is not None:
      with self.queued_lock:
        self.queued.discard(uri)
      document = self.documents.get(uri)
      if document is None:
        continue
      path = uri_to_path(uri)
      cwd = nearest_directory(path.parent)
      try:
        output = self.runner.output(path, cwd, document.text)
        diagnostics = (
          None
          if output is None
          else parse(self.linter, path, cwd, output, document.text, self.positions)
        )
      except Exception as error:  # noqa: BLE001 -- one bad file must not stop the server
        log(f"linting {uri} failed: {error!r}")
        continue
      # Closed, or changed while the lint ran (that change queued a new lint).
      if diagnostics is None or self.documents.get(uri) is not document:
        continue
      report: JsonObject = {"uri": uri, "diagnostics": diagnostics}
      if document.version is not None:
        report["version"] = document.version
      self.conn.notify("textDocument/publishDiagnostics", report)

  # -- dispatch ---------------------------------------------------------

  def serve(self) -> int:
    """Serve until `exit` or end of input; the process exit status."""
    shut_down = False
    while (message := self.conn.read()) is not None:
      method = as_str(message.get("method"))
      params = as_object(message.get("params"))
      raw_id = message.get("id")
      request_id = raw_id if isinstance(raw_id, (int, str)) else None
      document = as_object(params.get("textDocument"))
      uri = as_str(document.get("uri"))
      version = document.get("version")
      if method == "initialize":
        self.conn.reply(request_id, self.initialize(params))
      elif method == "initialized":
        self.initialized()
      elif method == "shutdown":
        shut_down = True
        self.conn.reply(request_id, None)
      elif method == "exit":
        break
      elif method == "textDocument/didOpen" and uri:
        text = as_str(document.get("text")) or ""
        self.documents[uri] = Document(as_version(version), text)
        self.schedule(uri)
      elif method == "textDocument/didChange" and uri and uri in self.documents:
        changes = params.get("contentChanges")
        last = as_object(changes[-1]) if isinstance(changes, list) and changes else {}
        text = as_str(last.get("text"))
        if text is not None:
          self.documents[uri] = Document(as_version(version), text)
          self.schedule(uri)
      elif method == "textDocument/didSave" and uri and uri in self.documents:
        # The text is unchanged; a config file next to it may not be.
        self.schedule(uri)
      elif method == "textDocument/didClose" and uri:
        _ = self.documents.pop(uri, None)
        self.conn.notify(
          "textDocument/publishDiagnostics", {"uri": uri, "diagnostics": []}
        )
      elif request_id is not None and method is not None:
        self.conn.reply(
          request_id,
          error={"code": -32601, "message": f"{method} is not supported"},
        )
    self.runner.stop()
    self.pending.put(None)
    return 0 if shut_down else 1


def uri_to_path(uri: str) -> Path:
  return Path(unquote(urlparse(uri).path))


def as_object(value: Json) -> JsonObject:
  return value if isinstance(value, dict) else {}


def as_str(value: Json) -> str | None:
  return value if isinstance(value, str) else None


def as_version(value: Json) -> int | None:
  return value if isinstance(value, int) and not isinstance(value, bool) else None


def as_strings(value: Json) -> list[str]:
  return (
    [item for item in value if isinstance(item, str)] if isinstance(value, list) else []
  )


if __name__ == "__main__":
  # os._exit, not a return: interpreter shutdown would wait for, or abort on,
  # the worker thread if it is mid-publish holding stdout's lock. Every message
  # is already flushed and the running lint killed.
  os._exit(Server(parse_args(sys.argv[1:])).serve())
