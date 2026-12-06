#!/usr/bin/env python3
"""Run a language server and pass on only the diagnostics it should report.

The basedpyright pattern of the Python setup, for a server that cannot switch its
rules off one by one: every request, response and notification passes through
unchanged, except `textDocument/publishDiagnostics`, which keeps only the
diagnostics whose message matches one of the `--keep` regular expressions or whose
code matches one of the `--keep-code` ones (all of them when neither is given).
The rest are reported by other tools and would otherwise show up twice.

`--drop-duplicate DROPPED=KEPT` drops a diagnostic with code DROPPED when one with
code KEPT starts at the same position: two checks inside one server reporting the
same finding (clangd: a clang-tidy check and the compiler warning it repeats),
where switching either off would lose what only it finds. A pair whose two
reports point at different parts of one expression (memset's call and its size
argument) takes `--drop-duplicate-on-line`, which matches anywhere on the line.
Either side may name the diagnostic's `source` too, CODE@SOURCE: rust-analyzer
publishes its own analysis and the cargo check's rustc/clippy results in one
list, and its live errors repeat what rustc reports after a save. `*@SOURCE` on
both sides means the same code from the two sources
(`*@rust-analyzer=*@rustc`); a KEPT of `@SOURCE` is a diagnostic of that source
without a code (rustc's syntax errors).
A code-less diagnostic right after a dropped one goes with it unless it has a
source other than the dropped one's: clangd sends a diagnostic's notes that way,
without a source, to a client without relatedInformation support (Helix).

The client's `initialize` request reaches the server without its pull-diagnostics
capabilities (`textDocument.diagnostic`, `workspace.diagnostics`), and the
server's answer reaches the client without `diagnosticProvider`, so the server
publishes every diagnostic, the client pulls none, and all of them pass through
here: a client that accepts dynamic registration (omp) would otherwise get
basedpyright's pulled diagnostics, parse errors included, around this filter,
and rust-analyzer advertises pull diagnostics to every client.

A publish without a `version` gets the version of the document the server was
last sent (didOpen / didChange), as rust-analyzer stamps its cargo check results.
Clients that wait for a fresh report trust a versioned publish at once; omp takes
an unversioned empty one from a newly started server as a placeholder and keeps
waiting for up to 12 s.

Run: lsp-diagnostic-filter.py [--keep REGEX | --keep-code REGEX
                               | --drop-duplicate DROPPED=KEPT
                               | --drop-duplicate-on-line DROPPED=KEPT] ... -- SERVER [ARG ...]
"""

import json
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import IO, cast

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None

PUBLISH = b'"textDocument/publishDiagnostics"'
DOCUMENT_SYNC = b'"textDocument/did'
INITIALIZE = b'"initialize"'
DIAGNOSTIC_PROVIDER = b'"diagnosticProvider"'
ANY_CODE = "*"
USAGE = (
  "usage: lsp-diagnostic-filter.py [--keep REGEX | --keep-code REGEX"
  " | --drop-duplicate DROPPED=KEPT | --drop-duplicate-on-line DROPPED=KEPT]"
  " ... -- SERVER [ARG ...]"
)


@dataclass(frozen=True)
class Keep:
  """Which diagnostics pass: a message `messages` matches, or a code `codes` matches.

  With no pattern at all, every diagnostic passes.
  """

  messages: list[re.Pattern[str]]
  codes: list[re.Pattern[str]]

  def __call__(self, diagnostic: Json) -> bool:
    if not isinstance(diagnostic, dict):
      return False
    if not self.messages and not self.codes:
      return True
    message, code = diagnostic.get("message"), diagnostic.get("code")
    return (
      isinstance(message, str)
      and any(pattern.search(message) for pattern in self.messages)
    ) or (isinstance(code, str) and any(pattern.search(code) for pattern in self.codes))


@dataclass(frozen=True)
class Report:
  """One side of a duplicate pair.

  `code` ANY_CODE: the dropped diagnostic's own code; None: no code.
  `source` None: any source.
  """

  code: str | None
  source: str | None


@dataclass(frozen=True)
class Duplicate:
  """A diagnostic `dropped` describes goes when one `kept` describes starts where it
  starts (on its line, with `on_line`)."""

  dropped: Report
  kept: Report
  on_line: bool


type Duplicates = dict[str, list[Duplicate]]
"""Dropped code (ANY_CODE for any) -> the pairs that drop a diagnostic with it."""

DROP_FLAGS = {"--drop-duplicate": False, "--drop-duplicate-on-line": True}


def parse_report(text: str) -> Report:
  code, at, source = text.partition("@")
  return Report(code or None, source if at else None)


def parse_duplicate(value: str, on_line: bool) -> Duplicate | None:
  """The pair DROPPED=KEPT means, or None if it is malformed or would match itself."""
  dropped_text, equals, kept_text = value.partition("=")
  if not equals:
    return None
  dropped, kept = parse_report(dropped_text), parse_report(kept_text)
  sources_differ = (
    None not in (dropped.source, kept.source) and dropped.source != kept.source
  )
  well_formed = (
    dropped.code is not None
    and "" not in (dropped.source, kept.source)
    and (kept.code is not None or kept.source is not None)
    and (dropped.code == ANY_CODE) == (kept.code == ANY_CODE)
    and (dropped.code != kept.code or sources_differ)
  )
  return Duplicate(dropped, kept, on_line) if well_formed else None


def parse_args(argv: list[str]) -> tuple[Keep, Duplicates, list[str]]:
  if "--" not in argv:
    sys.exit(USAGE)
  split = argv.index("--")
  options, command = argv[:split], argv[split + 1 :]
  flags, values = options[::2], options[1::2]
  if (
    not command
    or not options
    or len(options) % 2
    or any(flag not in ("--keep", "--keep-code", *DROP_FLAGS) for flag in flags)
  ):
    sys.exit(USAGE)
  pairs = list(zip(flags, values, strict=True))
  duplicates: Duplicates = {}
  for flag, value in pairs:
    if flag in DROP_FLAGS:
      duplicate = parse_duplicate(value, DROP_FLAGS[flag])
      if duplicate is None or duplicate.dropped.code is None:
        sys.exit(USAGE)
      duplicates.setdefault(duplicate.dropped.code, []).append(duplicate)
  return (
    Keep(
      [re.compile(v) for flag, v in pairs if flag == "--keep"],
      [re.compile(v) for flag, v in pairs if flag == "--keep-code"],
    ),
    duplicates,
    command,
  )


class DocumentVersions:
  """The version of each open document, as the client last sent it to the server."""

  def __init__(self) -> None:
    self._versions: dict[str, int] = {}
    self._lock: threading.Lock = threading.Lock()

  def record(self, body: bytes) -> None:
    """Note the version a client didOpen / didChange carries; forget it on didClose."""
    message = cast("Json", json.loads(body))
    if not isinstance(message, dict):
      return
    params = message.get("params")
    document = params.get("textDocument") if isinstance(params, dict) else None
    uri = document.get("uri") if isinstance(document, dict) else None
    if not isinstance(document, dict) or not isinstance(uri, str):
      return
    version = document.get("version")
    with self._lock:
      if message.get("method") == "textDocument/didClose":
        _ = self._versions.pop(uri, None)
      elif isinstance(version, int) and message.get("method") in (
        "textDocument/didOpen",
        "textDocument/didChange",
      ):
        self._versions[uri] = version

  def get(self, uri: str) -> int | None:
    with self._lock:
      return self._versions.get(uri)


def read_frame(stream: IO[bytes]) -> bytes | None:
  """One message body, or None at end of stream."""
  length: int | None = None
  while line := stream.readline():
    line = line.strip()
    if not line:
      break
    name, _, value = line.partition(b":")
    if name.lower() == b"content-length":
      length = int(value)
  if length is None:
    return None
  return stream.read(length)


def write_frame(stream: IO[bytes], body: bytes) -> None:
  _ = stream.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
  stream.flush()


type Anchor = tuple[str | None, str | None, int | None, int | None]
"""(source, code, start line, start character); None source: any; None code: no
code; None character: anywhere on the line."""


def start(diagnostic: dict[str, Json]) -> tuple[int | None, int | None]:
  """(line, character) where `diagnostic` starts."""
  where = diagnostic.get("range")
  begin = where.get("start") if isinstance(where, dict) else None
  if not isinstance(begin, dict):
    return None, None
  line, character = begin.get("line"), begin.get("character")
  return (
    line if isinstance(line, int) else None,
    character if isinstance(character, int) else None,
  )


def describe(diagnostic: dict[str, Json]) -> tuple[str | None, Json]:
  """(source, code) of `diagnostic`; a source that is not a string counts as none."""
  source = diagnostic.get("source")
  return (source if isinstance(source, str) else None), diagnostic.get("code")


def drop_duplicates(diagnostics: list[Json], duplicates: Duplicates) -> list[Json]:
  """`diagnostics` without the duplicates, each with the code-less notes after it."""
  anchors: set[Anchor] = set()
  for diagnostic in diagnostics:
    if not isinstance(diagnostic, dict):
      continue
    source, code = describe(diagnostic)
    if code is None or isinstance(code, str):
      line, character = start(diagnostic)
      anchors.update(
        (one_source, code, line, one_character)
        for one_source in {source, None}
        for one_character in (character, None)
      )
  kept: list[Json] = []
  dropped_source: str | None = None
  dropping = False
  for diagnostic in diagnostics:
    source, code = (
      describe(diagnostic) if isinstance(diagnostic, dict) else (None, None)
    )
    if code is None and dropping and source in (None, dropped_source):
      continue
    dropping = False
    if isinstance(diagnostic, dict) and isinstance(code, str):
      line, character = start(diagnostic)
      dropping = any(
        (
          pair.kept.source,
          code if pair.kept.code == ANY_CODE else pair.kept.code,
          line,
          None if pair.on_line else character,
        )
        in anchors
        for pair in (*duplicates.get(code, ()), *duplicates.get(ANY_CODE, ()))
        if pair.dropped.source in (None, source)
      )
      dropped_source = source
    if not dropping:
      kept.append(diagnostic)
  return kept


def filter_publish(
  body: bytes, keep: Keep, duplicates: Duplicates, versions: DocumentVersions
) -> bytes:
  """`body` with only the kept diagnostics and a version, if it publishes diagnostics."""
  message = cast("Json", json.loads(body))
  if (
    not isinstance(message, dict)
    or message.get("method") != "textDocument/publishDiagnostics"
  ):
    return body
  params = message.get("params")
  diagnostics = params.get("diagnostics") if isinstance(params, dict) else None
  if not isinstance(params, dict) or not isinstance(diagnostics, list):
    return body
  kept = [d for d in diagnostics if keep(d)]
  params["diagnostics"] = drop_duplicates(kept, duplicates) if duplicates else kept
  uri = params.get("uri")
  if params.get("version") is None and isinstance(uri, str):
    version = versions.get(uri)
    if version is not None:
      params["version"] = version
  return json.dumps(message, separators=(",", ":")).encode()


def without_pull_diagnostics(body: bytes, initialize: "Initialize") -> bytes:
  """`body` without the pull-diagnostics client capabilities, if it is `initialize`.

  Notes the request's id, for `without_diagnostic_provider`."""
  message = cast("Json", json.loads(body))
  if not isinstance(message, dict) or message.get("method") != "initialize":
    return body
  initialize.request_id = message.get("id")
  params = message.get("params")
  capabilities = params.get("capabilities") if isinstance(params, dict) else None
  if not isinstance(capabilities, dict):
    return body
  for scope, capability in (
    ("textDocument", "diagnostic"),
    ("workspace", "diagnostics"),
  ):
    section = capabilities.get(scope)
    if isinstance(section, dict):
      _ = section.pop(capability, None)
  return json.dumps(message, separators=(",", ":")).encode()


def without_diagnostic_provider(body: bytes, initialize: "Initialize") -> bytes:
  """`body` without the server's `diagnosticProvider`, if it answers `initialize`."""
  message = cast("Json", json.loads(body))
  if (
    not isinstance(message, dict)
    or "method" in message
    or initialize.request_id is None
    or message.get("id") != initialize.request_id
  ):
    return body
  result = message.get("result")
  capabilities = result.get("capabilities") if isinstance(result, dict) else None
  if not isinstance(capabilities, dict):
    return body
  _ = capabilities.pop("diagnosticProvider", None)
  return json.dumps(message, separators=(",", ":")).encode()


@dataclass
class Initialize:
  """The id of the client's `initialize` request, once it has passed."""

  request_id: Json = None


def copy_client_frames(
  source: IO[bytes],
  target: IO[bytes],
  versions: DocumentVersions,
  initialize: Initialize,
) -> None:
  """Client to server, frame by frame, until the client closes its end.

  Each document's version, and the `initialize` id, is recorded before its frame
  reaches the server, so the server cannot answer or publish for one this filter
  does not know yet.
  """
  try:
    while (body := read_frame(source)) is not None:
      if DOCUMENT_SYNC in body:
        versions.record(body)
      elif INITIALIZE in body:
        body = without_pull_diagnostics(body, initialize)
      write_frame(target, body)
    target.close()
  except BrokenPipeError:  # the server exited first; main() reports its status
    return


def server_frame(
  body: bytes,
  keep: Keep,
  duplicates: Duplicates,
  versions: DocumentVersions,
  initialize: Initialize,
) -> bytes:
  """`body` as the client gets it."""
  if PUBLISH in body:
    return filter_publish(body, keep, duplicates, versions)
  if DIAGNOSTIC_PROVIDER in body:
    return without_diagnostic_provider(body, initialize)
  return body


def main() -> int:
  keep, duplicates, command = parse_args(sys.argv[1:])
  server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
  assert server.stdin is not None and server.stdout is not None
  versions = DocumentVersions()
  initialize = Initialize()
  client_out = sys.stdout.buffer
  copier = threading.Thread(
    target=copy_client_frames,
    args=(sys.stdin.buffer, server.stdin, versions, initialize),
    daemon=True,
  )
  copier.start()
  try:
    while (body := read_frame(server.stdout)) is not None:
      write_frame(
        client_out, server_frame(body, keep, duplicates, versions, initialize)
      )
  finally:
    if server.poll() is None:
      server.terminate()
  return server.wait()


if __name__ == "__main__":
  sys.exit(main())
