#!/usr/bin/env python3
"""Run vscode-eslint-language-server with a user-level ESLint config as the fallback.

ESLint has no "default config": in a project without eslint.config.* it lints
nothing. This proxy sits between the editor and the server and lets the
project's own configuration win: every message passes through unchanged except
the editor's answers to the server's `workspace/configuration` requests (one
per linted file). For each file it looks for an ESLint config above it:

  eslint.config.{js,mjs,cjs,ts,mts,cts}, .eslintrc{,.js,.cjs,.yaml,.yml,.json},
  or a package.json with an "eslintConfig" key

  none found   -> options.overrideConfigFile = FALLBACK_CONFIG and nodePath =
                  its node_modules (that config's own ESLint and plugins), plus
                  options.overrideConfig = that config's editor-only processor,
                  which drops ESLint's "Parsing error" for a syntax error:
                  typescript-language-server reports every syntax error
  flat config  -> unchanged, except nodePath = the fallback node_modules when
                  no node_modules/eslint is installed above the file, so the
                  project's config still runs
  legacy config-> unchanged (it needs the project's own ESLint 8)

A file ESLint could not lint is never silently clean: the server's pull result
for it (textDocument/diagnostic) gets one diagnostic saying why, when the
server reported a failure for it (`eslint/status`, the error it logged), or the
file has a legacy config and no ESLint of its own to run it.

Run: eslint-fallback-config.py --config FALLBACK_CONFIG -- SERVER [ARG ...]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import IO, cast
from urllib.parse import unquote, urlparse

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type JsonObject = dict[str, Json]
type RequestId = int | str

USAGE = "usage: eslint-fallback-config.py --config FALLBACK_CONFIG -- SERVER [ARG ...]"
FLAT_CONFIGS = tuple(
  f"eslint.config.{ext}" for ext in ("js", "mjs", "cjs", "ts", "mts", "cts")
)
LEGACY_CONFIGS = tuple(
  f".eslintrc{ext}" for ext in ("", ".js", ".cjs", ".yaml", ".yml", ".json")
)
# Defined in the fallback config (~/.config/eslint/eslint.config.mjs).
EDITOR_PROCESSOR = "editor/without-syntax-errors"
# vscode-eslint's `eslint/status` states; window/logMessage's Error type.
STATUS_OK = 1
LOG_ERROR = 1
# showErrorMessage's header line before the error's stack.
UNEXPECTED_ERROR = "An unexpected error occurred:"


def parse_args(argv: list[str]) -> tuple[Path, list[str]]:
  if len(argv) < 4 or argv[0] != "--config" or argv[2] != "--":
    sys.exit(USAGE)
  return Path(argv[1]).expanduser().resolve(), argv[3:]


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


def encode(message: JsonObject) -> bytes:
  return json.dumps(message, separators=(",", ":")).encode()


def nearest_config(directory: Path) -> tuple[str, Path] | None:
  """('flat' | 'legacy', its path) for the nearest ESLint config at or above `directory`."""
  for kind, names in (("flat", FLAT_CONFIGS), ("legacy", LEGACY_CONFIGS)):
    for name in names:
      if (directory / name).is_file():
        return kind, directory / name
  package = directory / "package.json"
  if package.is_file():
    try:
      manifest = cast("Json", json.loads(package.read_text()))
    except (OSError, ValueError):
      manifest = None
    if isinstance(manifest, dict) and "eslintConfig" in manifest:
      return "legacy", package
  parent = directory.parent
  return None if parent == directory else nearest_config(parent)


def has_local_eslint(directory: Path) -> bool:
  if (directory / "node_modules" / "eslint" / "package.json").is_file():
    return True
  parent = directory.parent
  return parent != directory and has_local_eslint(parent)


def not_linted(reason: str) -> JsonObject:
  """The diagnostic that stands in for the findings of a file ESLint did not lint."""
  start: JsonObject = {"line": 0, "character": 0}
  return {
    "range": {"start": start, "end": start},
    "severity": 1,
    "source": "eslint",
    "message": f"ESLint did not lint this file: {reason}",
  }


class Proxy:
  def __init__(self, fallback_config: Path, server: subprocess.Popen[bytes]) -> None:
    self.fallback_config: Path = fallback_config
    self.fallback_modules: Path = fallback_config.parent / "node_modules"
    self.server: subprocess.Popen[bytes] = server
    # Server-to-editor `workspace/configuration` request ids -> their scope URIs.
    self.pending: dict[RequestId, list[str | None]] = {}
    # Editor-to-server `textDocument/diagnostic` request ids -> their document URIs.
    self.pulls: dict[RequestId, str] = {}
    # Document URIs -> why ESLint did not lint them.
    self.failures: dict[str, str] = {}
    # The last error the server logged: the reason of its next failed status.
    self.last_error: str | None = None
    self.lock: threading.Lock = threading.Lock()

  def adjust(self, settings: Json, scope_uri: str | None) -> Json:
    """`settings` for the file `scope_uri`, with the fallback config where it applies."""
    if not isinstance(settings, dict) or scope_uri is None:
      return settings
    parsed = urlparse(scope_uri)
    if parsed.scheme != "file":
      return settings
    directory = Path(unquote(parsed.path)).parent
    config = nearest_config(directory)
    failure: str | None = None
    if config is None:
      options = settings.get("options")
      settings["options"] = {
        **(options if isinstance(options, dict) else {}),
        "overrideConfigFile": str(self.fallback_config),
        "overrideConfig": {"processor": EDITOR_PROCESSOR},
      }
      settings["nodePath"] = str(self.fallback_modules)
    elif not has_local_eslint(directory):
      kind, path = config
      if kind == "flat":
        settings["nodePath"] = str(self.fallback_modules)
      else:
        failure = (
          f"{path} is a legacy ESLint config, which only the project's own"
          " ESLint 8 runs, and no node_modules/eslint is installed above it"
        )
    with self.lock:
      if failure is None:
        _ = self.failures.pop(scope_uri, None)
      else:
        self.failures[scope_uri] = failure
    return settings

  def to_server(self, body: bytes) -> bytes:
    """An editor message, with configuration answers adjusted."""
    message = cast("Json", json.loads(body))
    if not isinstance(message, dict):
      return body
    request_id = message.get("id")
    if not isinstance(request_id, (int, str)):
      return body
    if message.get("method") == "textDocument/diagnostic":
      params = message.get("params")
      document = params.get("textDocument") if isinstance(params, dict) else None
      uri = document.get("uri") if isinstance(document, dict) else None
      if isinstance(uri, str):
        with self.lock:
          self.pulls[request_id] = uri
      return body
    if "method" in message:
      return body
    with self.lock:
      scopes = self.pending.pop(request_id, None)
    result = message.get("result")
    if scopes is None or not isinstance(result, list):
      return body
    message["result"] = [
      self.adjust(item, scope) for item, scope in zip(result, scopes, strict=False)
    ]
    return encode(message)

  def remember(self, message: JsonObject) -> None:
    """Note a server `workspace/configuration` request and the files it asks about."""
    request_id = message.get("id")
    params = message.get("params")
    items = params.get("items") if isinstance(params, dict) else None
    if not isinstance(request_id, (int, str)) or not isinstance(items, list):
      return
    scopes = [
      scope if isinstance(scope, str) else None
      for scope in (
        item.get("scopeUri") if isinstance(item, dict) else None for item in items
      )
    ]
    with self.lock:
      self.pending[request_id] = scopes

  def note_log(self, message: JsonObject) -> None:
    """Keep the first line of an error the server logs (an error's stack follows its header)."""
    params = message.get("params")
    if not isinstance(params, dict) or params.get("type") != LOG_ERROR:
      return
    text = params.get("message")
    if isinstance(text, str) and text.strip() and text.strip() != UNEXPECTED_ERROR:
      self.last_error = text.strip().splitlines()[0]

  def note_status(self, message: JsonObject) -> None:
    """A failed `eslint/status` marks its file as not linted; an ok one clears it."""
    params = message.get("params")
    uri = params.get("uri") if isinstance(params, dict) else None
    if not isinstance(params, dict) or not isinstance(uri, str):
      return
    with self.lock:
      if params.get("state") == STATUS_OK:
        _ = self.failures.pop(uri, None)
      else:
        self.failures[uri] = self.last_error or "the ESLint server failed on it"
        self.last_error = None

  def to_editor(self, body: bytes) -> bytes:
    """A server message: noted when it reports on a file; a pull result, completed."""
    if (
      not self.pulls
      and b'"workspace/configuration"' not in body
      and b'"eslint/status"' not in body
      and b'"window/logMessage"' not in body
    ):
      return body
    message = cast("Json", json.loads(body))
    if not isinstance(message, dict):
      return body
    method = message.get("method")
    if method == "workspace/configuration":
      self.remember(message)
    elif method == "window/logMessage":
      self.note_log(message)
    elif method == "eslint/status":
      self.note_status(message)
    elif method is None:
      return self.complete_pull(message, body)
    return body

  def complete_pull(self, message: JsonObject, body: bytes) -> bytes:
    """A pull result: an empty report for a file ESLint did not lint says why."""
    request_id = message.get("id")
    if not isinstance(request_id, (int, str)):
      return body
    with self.lock:
      uri = self.pulls.pop(request_id, None)
      failure = None if uri is None else self.failures.get(uri)
    result = message.get("result")
    if (
      failure is None
      or not isinstance(result, dict)
      or result.get("kind") != "full"
      or result.get("items")
    ):
      return body
    result["items"] = [not_linted(failure)]
    return encode(message)

  def editor_to_server(self) -> None:
    assert self.server.stdin is not None
    try:
      while (body := read_frame(sys.stdin.buffer)) is not None:
        write_frame(self.server.stdin, self.to_server(body))
      self.server.stdin.close()
    except BrokenPipeError:  # the server exited first; run() reports its status
      return

  def run(self) -> int:
    assert self.server.stdout is not None
    threading.Thread(target=self.editor_to_server, daemon=True).start()
    try:
      while (body := read_frame(self.server.stdout)) is not None:
        write_frame(sys.stdout.buffer, self.to_editor(body))
    finally:
      if self.server.poll() is None:
        self.server.terminate()
    return self.server.wait()


def main() -> int:
  fallback_config, command = parse_args(sys.argv[1:])
  server = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
  return Proxy(fallback_config, server).run()


if __name__ == "__main__":
  # os._exit, not sys.exit: the editor-reader thread may still hold stdin's
  # buffer lock, and interpreter shutdown would abort on it.
  os._exit(main())
