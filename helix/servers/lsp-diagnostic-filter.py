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

`--keep-capability NAME` (repeatable) also cuts the server's answer down to the
top-level capabilities named, `diagnosticProvider` still excepted, so a client
that merges every server's hover, completion, goto, references, signature help
and inlay hints (Zed) gets them from the other servers only: basedpyright beside
ty keeps textDocumentSync, codeActionProvider, executeCommandProvider and
workspace. Without it every capability passes. With it, a `client/registerCapability`
or `client/unregisterCapability` request from the server keeps only the
entries for kept capabilities (the method a registration names maps to its
static capability; file watching and configuration always pass, having none),
and one with no entry left is answered `null` here and never reaches the client.

A number `textDocumentSync` N other than 0 (None) reaches the client spelled out,
`{"openClose": true, "change": N, "save": {"includeText": false}}`, as the VS Code
client, Helix and Neovim read it already: Zed sends didSave only to a server whose
options ask for it, and fortls publishes diagnostics only on open, save and close.

A publish without a `version` gets the version of the document the server was
last sent, as rust-analyzer stamps its cargo check results, but only while no
didChange has come since the last didOpen / didSave: then every text the server
has been sent is that version's. After a didChange the report may be on the text
before or after it, so it passes unversioned, as the server sent it. Clients that
wait for a fresh report trust a versioned publish at once (omp, Helix, Zed), so a
stale stamp would pass old positions off as current; omp takes an unversioned
empty one from a newly started server as a placeholder and keeps waiting for up
to 12 s, but it sends didSave after each didChange, so its reports are stamped.

`--no-complete-after REGEX` (repeatable) guards the server's completion against
a client whose Enter accepts the selected item (Zed), where a menu open at the
end of a line turns the newline into an edit. The filter then keeps each open
document's text and reads the line a `textDocument/completion` request is on:
  * the text up to the cursor matches a REGEX (a slot that only takes a new
    name, `end program p|` for fortls) or ends in a number (`x = 2|`, `1.0e5_dp|`,
    a word to Zed, which asks on digits) -> answered here, empty;
  * otherwise the server's answer keeps only the items whose filterText (else
    label) starts with the word before the cursor, case-insensitive -- Zed's
    fuzzy match took `ishft` for `end if|` -- and none at all when one of them
    IS that word (`then|`: Enter must break the line, not accept it).
Every list the guard touches is `isIncomplete`, so the client asks again on the
next keystroke instead of filtering a menu the guard would no longer give. A
partial word with a real prefix match still accepts on Enter (`n = nor|` ->
`norm2`); that is what Enter-accepts means. Documents past a 64 Mi-character
budget are not kept, and a request on one passes unguarded.

The filter exits with the server's status once the server's output ends, even
while the client still holds its input open.

Run: lsp-diagnostic-filter.py [--keep REGEX | --keep-code REGEX
                               | --drop-duplicate DROPPED=KEPT
                               | --drop-duplicate-on-line DROPPED=KEPT
                               | --keep-capability NAME
                               | --no-complete-after REGEX] ... -- SERVER [ARG ...]
"""

import json
import os
import re
import subprocess
import sys
import threading
from contextlib import suppress
from dataclasses import dataclass
from typing import IO, NoReturn, cast

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None

PUBLISH = b'"textDocument/publishDiagnostics"'
DOCUMENT_SYNC = b'"textDocument/did'
COMPLETION = b'"textDocument/completion"'
INITIALIZE = b'"initialize"'
CAPABILITIES = b'"capabilities"'
REGISTRATION_LISTS = {
  "client/registerCapability": "registrations",
  # Misspelt in the spec, kept so for compatibility.
  "client/unregisterCapability": "unregisterations",
}
REGISTRATIONS = tuple(b'"%s"' % method.encode() for method in REGISTRATION_LISTS)
# Registration method -> the static capability it registers (LSP 3.18).
# textDocument/diagnostic is left out: diagnosticProvider never passes.
REGISTERED_CAPABILITY = {
  **dict.fromkeys(
    (
      "textDocument/didOpen",
      "textDocument/didChange",
      "textDocument/didClose",
      "textDocument/willSave",
      "textDocument/willSaveWaitUntil",
      "textDocument/didSave",
    ),
    "textDocumentSync",
  ),
  "notebookDocument/sync": "notebookDocumentSync",
  "textDocument/completion": "completionProvider",
  "textDocument/hover": "hoverProvider",
  "textDocument/signatureHelp": "signatureHelpProvider",
  "textDocument/declaration": "declarationProvider",
  "textDocument/definition": "definitionProvider",
  "textDocument/typeDefinition": "typeDefinitionProvider",
  "textDocument/implementation": "implementationProvider",
  "textDocument/references": "referencesProvider",
  "textDocument/documentHighlight": "documentHighlightProvider",
  "textDocument/documentSymbol": "documentSymbolProvider",
  "textDocument/codeAction": "codeActionProvider",
  "textDocument/codeLens": "codeLensProvider",
  "textDocument/documentLink": "documentLinkProvider",
  "textDocument/documentColor": "colorProvider",
  "textDocument/formatting": "documentFormattingProvider",
  "textDocument/rangeFormatting": "documentRangeFormattingProvider",
  "textDocument/rangesFormatting": "documentRangeFormattingProvider",
  "textDocument/onTypeFormatting": "documentOnTypeFormattingProvider",
  "textDocument/rename": "renameProvider",
  "textDocument/foldingRange": "foldingRangeProvider",
  "textDocument/selectionRange": "selectionRangeProvider",
  "textDocument/prepareCallHierarchy": "callHierarchyProvider",
  "textDocument/semanticTokens": "semanticTokensProvider",
  "textDocument/linkedEditingRange": "linkedEditingRangeProvider",
  "textDocument/moniker": "monikerProvider",
  "textDocument/prepareTypeHierarchy": "typeHierarchyProvider",
  "textDocument/inlineValue": "inlineValueProvider",
  "textDocument/inlayHint": "inlayHintProvider",
  "textDocument/inlineCompletion": "inlineCompletionProvider",
  "workspace/symbol": "workspaceSymbolProvider",
  "workspace/executeCommand": "executeCommandProvider",
  **dict.fromkeys(
    (
      "workspace/didChangeWorkspaceFolders",
      "workspace/willCreateFiles",
      "workspace/didCreateFiles",
      "workspace/willRenameFiles",
      "workspace/didRenameFiles",
      "workspace/willDeleteFiles",
      "workspace/didDeleteFiles",
      "workspace/textDocumentContent",
    ),
    "workspace",
  ),
}
# Registrations without a server capability: they only ask the client to tell
# this server about file and configuration changes, which no client merges.
ALWAYS_REGISTERED = frozenset(
  ("workspace/didChangeWatchedFiles", "workspace/didChangeConfiguration")
)
ANY_CODE = "*"
KEEP_CAPABILITY = "--keep-capability"
NO_COMPLETE_AFTER = "--no-complete-after"
USAGE = (
  "usage: lsp-diagnostic-filter.py [--keep REGEX | --keep-code REGEX"
  " | --drop-duplicate DROPPED=KEPT | --drop-duplicate-on-line DROPPED=KEPT"
  " | --keep-capability NAME | --no-complete-after REGEX] ... -- SERVER [ARG ...]"
)
# A number ending at the cursor: a word that starts with a digit (`2`, `2_int64`,
# the `0e5_dp` of `1.0e5_dp`) or an exponent after a digit and a point (`1.e5`).
NUMBER_AT_CURSOR = re.compile(r"(?<!\w)(?:\d\w*|\d+\.\d*[eEdDqQ]\w*)$")
WORD_AT_CURSOR = re.compile(r"\w+$")
LINE_BREAK = re.compile(r"\r\n|\r|\n")
# Characters of open-document text the guard keeps, all documents together.
DOCUMENT_BUDGET = 64 * 1024 * 1024
# Completion requests awaiting the server's answer; a server that never answers
# some (a cancelled request) cannot grow the table past this.
PENDING_LIMIT = 64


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


def parse_args(
  argv: list[str],
) -> tuple[Keep, Duplicates, frozenset[str] | None, list[re.Pattern[str]], list[str]]:
  """(diagnostics kept, duplicate pairs, capabilities kept, no-complete-after
  patterns, server command).

  Capabilities kept None: every one but `diagnosticProvider`. No pattern: no
  completion guard."""
  if "--" not in argv:
    sys.exit(USAGE)
  split = argv.index("--")
  options, command = argv[:split], argv[split + 1 :]
  flags, values = options[::2], options[1::2]
  if (
    not command
    or not options
    or len(options) % 2
    or any(
      flag
      not in ("--keep", "--keep-code", KEEP_CAPABILITY, NO_COMPLETE_AFTER, *DROP_FLAGS)
      for flag in flags
    )
  ):
    sys.exit(USAGE)
  pairs = list(zip(flags, values, strict=True))
  capabilities = frozenset(v for flag, v in pairs if flag == KEEP_CAPABILITY)
  if "" in capabilities:
    sys.exit(USAGE)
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
    capabilities if KEEP_CAPABILITY in flags else None,
    [re.compile(v) for flag, v in pairs if flag == NO_COMPLETE_AFTER],
    command,
  )


class DocumentVersions:
  """The version of each open document, as the client last sent it to the server,
  and which documents have changed since their last didOpen / didSave."""

  def __init__(self) -> None:
    self._versions: dict[str, int] = {}
    self._changed: set[str] = set()
    self._lock: threading.Lock = threading.Lock()

  def record(self, message: Json) -> None:
    """Note the version a client didOpen / didChange carries and whether it is a
    change; a didSave ends the change; forget the document on didClose."""
    if not isinstance(message, dict):
      return
    params = message.get("params")
    document = params.get("textDocument") if isinstance(params, dict) else None
    uri = document.get("uri") if isinstance(document, dict) else None
    if not isinstance(document, dict) or not isinstance(uri, str):
      return
    version = document.get("version")
    method = message.get("method")
    with self._lock:
      if isinstance(version, int) and method in (
        "textDocument/didOpen",
        "textDocument/didChange",
      ):
        self._versions[uri] = version
      if method == "textDocument/didChange":
        self._changed.add(uri)
      elif method in ("textDocument/didOpen", "textDocument/didSave"):
        self._changed.discard(uri)
      elif method == "textDocument/didClose":
        _ = self._versions.pop(uri, None)
        self._changed.discard(uri)

  def get(self, uri: str) -> int | None:
    """The document's version, or None if it changed since its last didOpen /
    didSave."""
    with self._lock:
      return None if uri in self._changed else self._versions.get(uri)


def split_lines(text: str) -> list[str]:
  """`text`'s lines, without their breaks; LSP breaks lines at CR, LF and CRLF
  only."""
  return LINE_BREAK.split(text)


def line_index(line: str, character: int, encoding: str) -> int:
  """The index into `line` of the LSP `character` offset, counted in `encoding`'s
  code units, clamped to the line."""
  if encoding == "utf-32" or line.isascii():
    return max(0, min(character, len(line)))
  if encoding == "utf-8":
    return len(line.encode()[: max(0, character)].decode(errors="ignore"))
  units = 0
  for index, char in enumerate(line):
    if units >= character:
      return index
    units += 2 if ord(char) > 0xFFFF else 1
  return len(line)


def position(value: Json) -> tuple[int, int] | None:
  """(line, character) of an LSP Position, or None if it is not one."""
  if not isinstance(value, dict):
    return None
  line, character = value.get("line"), value.get("character")
  if isinstance(line, int) and isinstance(character, int):
    return line, character
  return None


def apply_change(lines: list[str], change: Json, encoding: str) -> int | None:
  """Apply one didChange content change to `lines` in place; the characters it
  added (negative: removed), or None if `change` is not one."""
  if not isinstance(change, dict) or not isinstance(text := change.get("text"), str):
    return None
  edit = change.get("range")
  if edit is None:
    before = sum(map(len, lines))
    lines[:] = split_lines(text)
    return sum(map(len, lines)) - before
  start = position(edit.get("start")) if isinstance(edit, dict) else None
  end = position(edit.get("end")) if isinstance(edit, dict) else None
  if start is None or end is None:
    return None
  last = len(lines) - 1
  (first_line, first_char), (end_line, end_char) = start, end
  first_line, end_line = min(first_line, last), min(end_line, last)
  head = lines[first_line][: line_index(lines[first_line], first_char, encoding)]
  tail = lines[end_line][line_index(lines[end_line], end_char, encoding) :]
  removed = sum(map(len, lines[first_line : end_line + 1]))
  replacement = split_lines(head + text + tail)
  lines[first_line : end_line + 1] = replacement
  return sum(map(len, replacement)) - removed


class OpenDocuments:
  """Each open document's lines as the client last sent them, within a budget of
  characters. Only the thread copying the client's frames uses it."""

  def __init__(self, budget: int) -> None:
    self._lines: dict[str, list[str]] = {}
    self._sizes: dict[str, int] = {}
    self._budget: int = budget
    self._used: int = 0

  def record(self, message: Json, encoding: str) -> None:
    """Follow a didOpen, didChange or didClose; a document whose change cannot be
    applied, or that outgrows the budget, is forgotten."""
    if not isinstance(message, dict) or not isinstance(
      params := message.get("params"), dict
    ):
      return
    document = params.get("textDocument")
    uri = document.get("uri") if isinstance(document, dict) else None
    if not isinstance(document, dict) or not isinstance(uri, str):
      return
    method = message.get("method")
    if method == "textDocument/didOpen":
      self._forget(uri)
      if isinstance(text := document.get("text"), str):
        self._keep(uri, split_lines(text), len(text))
    elif method == "textDocument/didChange":
      self._change(uri, params.get("contentChanges"), encoding)
    elif method == "textDocument/didClose":
      self._forget(uri)

  def before_cursor(
    self, uri: str, line: int, character: int, encoding: str
  ) -> str | None:
    """The text of `line` up to the cursor, or None if the document is not kept."""
    lines = self._lines.get(uri)
    if lines is None or not 0 <= line < len(lines):
      return None
    text = lines[line]
    return text[: line_index(text, character, encoding)]

  def _change(self, uri: str, changes: Json, encoding: str) -> None:
    lines = self._lines.get(uri)
    if lines is None:
      return
    size = self._sizes[uri]
    for change in changes if isinstance(changes, list) else [None]:
      added = apply_change(lines, change, encoding)
      if added is None:
        self._forget(uri)
        return
      size += added
    self._forget(uri)
    self._keep(uri, lines, size)

  def _keep(self, uri: str, lines: list[str], size: int) -> None:
    if self._used + size <= self._budget:
      self._lines[uri], self._sizes[uri] = lines, size
      self._used += size

  def _forget(self, uri: str) -> None:
    self._used -= self._sizes.pop(uri, 0)
    _ = self._lines.pop(uri, None)


@dataclass
class CompletionGuard:
  """The `--no-complete-after` patterns, the open documents they are read
  against, and the word typed for each completion request still awaiting the
  server's answer (written by the client thread, read by the server thread)."""

  patterns: list[re.Pattern[str]]
  documents: OpenDocuments
  pending: dict[int | str, str]
  lock: threading.Lock


def completion_answer(request_id: Json, items: list[Json]) -> bytes:
  result: dict[str, Json] = {"isIncomplete": True, "items": items}
  answer: dict[str, Json] = {"jsonrpc": "2.0", "id": request_id, "result": result}
  return json.dumps(answer, separators=(",", ":")).encode()


def guard_request(body: bytes, guard: CompletionGuard, encoding: str) -> bytes | None:
  """The empty answer to a completion request the guard refuses, or None to pass
  it on (noting the word typed, for `guard_answer`)."""
  message = cast("Json", json.loads(body))
  if (
    not isinstance(message, dict) or message.get("method") != "textDocument/completion"
  ):
    return None
  request_id = message.get("id")
  params = message.get("params")
  document = params.get("textDocument") if isinstance(params, dict) else None
  uri = document.get("uri") if isinstance(document, dict) else None
  at = position(params.get("position")) if isinstance(params, dict) else None
  if not isinstance(request_id, int | str) or not isinstance(uri, str) or at is None:
    return None
  before = guard.documents.before_cursor(uri, *at, encoding)
  if before is None:
    return None
  if NUMBER_AT_CURSOR.search(before) or any(p.search(before) for p in guard.patterns):
    return completion_answer(request_id, [])
  word = WORD_AT_CURSOR.search(before)
  with guard.lock:
    if len(guard.pending) >= PENDING_LIMIT:
      del guard.pending[next(iter(guard.pending))]
    guard.pending[request_id] = word.group().lower() if word else ""
  return None


def item_text(item: Json) -> str:
  """What a client matches `item` on: its filterText, else its label."""
  if not isinstance(item, dict):
    return ""
  text = item.get("filterText")
  if not isinstance(text, str):
    text = item.get("label")
  return text.lower() if isinstance(text, str) else ""


def guard_answer(body: bytes, guard: CompletionGuard) -> bytes:
  """`body` cut down to the items that start with the word typed, and to none
  when one is that word, if it answers a completion request the guard passed."""
  message = cast("Json", json.loads(body))
  request_id = message.get("id") if isinstance(message, dict) else None
  if (
    not isinstance(message, dict)
    or "method" in message
    or not isinstance(request_id, int | str)
  ):
    return body
  with guard.lock:
    word = guard.pending.pop(request_id, None)
  result = message.get("result")
  items = result.get("items") if isinstance(result, dict) else result
  if word is None or not isinstance(items, list):
    return body
  texts = [item_text(item) for item in items]
  if word and word in texts:
    return completion_answer(request_id, [])
  kept = [
    item for item, text in zip(items, texts, strict=True) if text.startswith(word)
  ]
  return completion_answer(request_id, kept)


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
  """`body` with only the kept diagnostics, and a version while the document is
  unchanged since its last didOpen / didSave, if it publishes diagnostics."""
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

  Notes the request's id, for `kept_capabilities`."""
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


def kept_capabilities(body: bytes, initialize: "Initialize") -> bytes:
  """`body` without the server's `diagnosticProvider` and any capability
  `--keep-capability` leaves out, and with a number `textDocumentSync` spelled
  out, if it answers `initialize`.

  Forgets the request's id, so no later frame is parsed for it."""
  message = cast("Json", json.loads(body))
  if (
    not isinstance(message, dict)
    or "method" in message
    or initialize.request_id is None
    or message.get("id") != initialize.request_id
  ):
    return body
  initialize.request_id = None
  result = message.get("result")
  capabilities = result.get("capabilities") if isinstance(result, dict) else None
  if not isinstance(result, dict) or not isinstance(capabilities, dict):
    return body
  kept = initialize.capabilities
  if kept is not None:
    capabilities = {k: v for k, v in capabilities.items() if k in kept}
    result["capabilities"] = capabilities
  _ = capabilities.pop("diagnosticProvider", None)
  # The encoding the client counts in is the one the answer it gets names.
  encoding = capabilities.get("positionEncoding")
  initialize.position_encoding = encoding if isinstance(encoding, str) else "utf-16"
  sync = capabilities.get("textDocumentSync")
  if isinstance(sync, int) and not isinstance(sync, bool) and sync != 0:
    capabilities["textDocumentSync"] = {
      "openClose": True,
      "change": sync,
      "save": {"includeText": False},
    }
  return json.dumps(message, separators=(",", ":")).encode()


def registration_kept(registration: Json, kept: frozenset[str]) -> bool:
  """Whether `registration` (or unregistration) is for a capability in `kept`."""
  method = registration.get("method") if isinstance(registration, dict) else None
  if not isinstance(method, str):
    return False
  return method in ALWAYS_REGISTERED or REGISTERED_CAPABILITY.get(method) in kept


def kept_registrations(
  body: bytes, kept: frozenset[str]
) -> tuple[bytes | None, bytes | None]:
  """(`body` as the client gets it, or None; the answer the server gets from here
  instead, or None) for a `client/(un)registerCapability` request: only the
  entries for capabilities in `kept` pass, and none left means the client never
  sees it."""
  message = cast("Json", json.loads(body))
  method = message.get("method") if isinstance(message, dict) else None
  key = REGISTRATION_LISTS.get(method) if isinstance(method, str) else None
  params = message.get("params") if isinstance(message, dict) else None
  entries = params.get(key) if isinstance(params, dict) and key else None
  if (
    not isinstance(message, dict)
    or not isinstance(params, dict)
    or key is None
    or not isinstance(entries, list)
  ):
    return body, None
  remaining = [entry for entry in entries if registration_kept(entry, kept)]
  if len(remaining) == len(entries):
    return body, None
  if remaining:
    params[key] = remaining
    return json.dumps(message, separators=(",", ":")).encode(), None
  answer: dict[str, Json] = {"jsonrpc": "2.0", "id": message.get("id"), "result": None}
  return None, json.dumps(answer, separators=(",", ":")).encode()


@dataclass
class Initialize:
  """The id of the client's `initialize` request, from when it passes until it is
  answered, the server capabilities the answer keeps (None: all but
  `diagnosticProvider`), and the position encoding it negotiates."""

  request_id: Json = None
  capabilities: frozenset[str] | None = None
  position_encoding: str = "utf-16"


class Output:
  """A peer's input, shared by the frames relayed to it and the answers given
  here, each from its own thread."""

  def __init__(self, stream: IO[bytes]) -> None:
    self._stream: IO[bytes] = stream
    self._lock: threading.Lock = threading.Lock()

  def write(self, body: bytes) -> None:
    """Raises BrokenPipeError once the peer has exited; after `close`, drops
    `body`: the server is shutting down."""
    with self._lock:
      if not self._stream.closed:
        write_frame(self._stream, body)

  def close(self) -> None:
    with self._lock:
      self._stream.close()


@dataclass(frozen=True)
class Relay:
  """What the filter knows and where its answers go."""

  keep: Keep
  duplicates: Duplicates
  versions: DocumentVersions
  initialize: Initialize
  guard: CompletionGuard | None
  to_server: Output
  to_client: Output


def copy_client_frames(source: IO[bytes], relay: Relay) -> None:
  """Client to server, frame by frame, until the client closes its end.

  Each document's version and change, and the `initialize` id, is recorded before its frame
  reaches the server, so the server cannot answer or publish for one this filter
  does not know yet. A completion request the guard refuses is answered here.
  """
  guard, initialize = relay.guard, relay.initialize
  try:
    while (body := read_frame(source)) is not None:
      if DOCUMENT_SYNC in body:
        message = cast("Json", json.loads(body))
        relay.versions.record(message)
        if guard is not None:
          guard.documents.record(message, initialize.position_encoding)
      elif INITIALIZE in body:
        body = without_pull_diagnostics(body, initialize)
      elif (
        guard is not None
        and COMPLETION in body
        and (answer := guard_request(body, guard, initialize.position_encoding))
      ):
        relay.to_client.write(answer)
        continue
      relay.to_server.write(body)
    relay.to_server.close()
  except BrokenPipeError:  # the server exited first; main() reports its status
    return


def server_frame(body: bytes, relay: Relay) -> bytes | None:
  """`body` as the client gets it, or None when it is answered here."""
  if PUBLISH in body:
    return filter_publish(body, relay.keep, relay.duplicates, relay.versions)
  if relay.guard is not None and relay.guard.pending and b'"result"' in body:
    body = guard_answer(body, relay.guard)
  kept = relay.initialize.capabilities
  if kept is not None and any(method in body for method in REGISTRATIONS):
    forwarded, answer = kept_registrations(body, kept)
    if answer is not None:
      # The server exited if this fails; its stdout ends next.
      with suppress(BrokenPipeError):
        relay.to_server.write(answer)
    return forwarded
  if relay.initialize.request_id is not None and CAPABILITIES in body:
    return kept_capabilities(body, relay.initialize)
  return body


def main() -> NoReturn:
  keep, duplicates, capabilities, patterns, command = parse_args(sys.argv[1:])
  server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
  assert server.stdin is not None and server.stdout is not None
  guard = (
    CompletionGuard(patterns, OpenDocuments(DOCUMENT_BUDGET), {}, threading.Lock())
    if patterns
    else None
  )
  relay = Relay(
    keep,
    duplicates,
    DocumentVersions(),
    Initialize(capabilities=capabilities),
    guard,
    Output(server.stdin),
    Output(sys.stdout.buffer),
  )
  copier = threading.Thread(
    target=copy_client_frames, args=(sys.stdin.buffer, relay), daemon=True
  )
  copier.start()
  try:
    while (body := read_frame(server.stdout)) is not None:
      if (forwarded := server_frame(body, relay)) is not None:
        relay.to_client.write(forwarded)
  finally:
    if server.poll() is None:
      server.terminate()
  # Not sys.exit: the copier may still be blocked reading stdin (a client that
  # keeps it open after `exit`), and interpreter shutdown aborts while a daemon
  # thread holds stdin's buffer lock. write_frame has flushed stdout.
  os._exit(server.wait())


if __name__ == "__main__":
  main()
