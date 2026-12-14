#!/usr/bin/env python3
"""Run lua-language-server and publish a versioned report for every analysed text.

lua-language-server publishes diagnostics only when they change: a file that
was always clean, or an edit that leaves the findings as they were, gets no
`textDocument/publishDiagnostics` at all. A client that waits for the report
on the version it sent (omp) then waits out its whole timeout. This proxy
passes every message through unchanged and, after each didOpen/didChange,
asks the server itself when the analysis of that text is finished: the
server's `textDocument/diagnostic` handler (enabled by `--preview`) waits for
the workspace to load, then runs the same diagnosis the server pushes and
answers once it is done. When that answer arrives, the document is still at
the version asked about, and the server has not published for that version,
its findings are the ones last published (it skips only an unchanged result,
and a clean file never had one): the proxy publishes them, or [], with the
version. A report is never sent before the analysis has finished.

The `diagnosticProvider` capability that `--preview` adds is removed from the
initialize result: the handler always answers "unchanged", so clients must
keep to pushed diagnostics. At most one probe per document is in flight; a
change while it runs probes again once it is answered.

Run: luals-diagnostics-done.py -- LUA-LANGUAGE-SERVER --preview [ARG ...]
"""

from __future__ import annotations

import itertools
import json
import os
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from typing import IO, NoReturn, cast

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type JsonObject = dict[str, Json]

NAME = "luals-diagnostics-done"
USAGE = f"usage: {NAME}.py -- LUA-LANGUAGE-SERVER --preview [ARG ...]"
PROBE_ID_PREFIX = f"{NAME}:"
PUBLISH = b'"textDocument/publishDiagnostics"'
DOCUMENT_SYNC = (
  b'"textDocument/didOpen"',
  b'"textDocument/didChange"',
  b'"textDocument/didClose"',
)
METHOD_NOT_FOUND = -32601


def log(message: str) -> None:
  print(f"{NAME}: {message}", file=sys.stderr, flush=True)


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
  return json.dumps(message, separators=(",", ":"), ensure_ascii=False).encode()


def as_object(value: Json) -> JsonObject:
  return value if isinstance(value, dict) else {}


def as_version(value: Json) -> int | None:
  return value if isinstance(value, int) and not isinstance(value, bool) else None


@dataclass
class Published:
  version: int | None
  diagnostics: list[Json]


@dataclass
class State:
  # Open documents -> the version the client sent last.
  versions: dict[str, int] = field(default_factory=dict)
  # Document -> the version its in-flight probe was sent for.
  probing: dict[str, int] = field(default_factory=dict)
  # Probe request id -> document.
  probes: dict[str, str] = field(default_factory=dict)
  # Document -> what the server published for it last.
  published: dict[str, Published] = field(default_factory=dict)
  initialize_id: Json = None
  probes_supported: bool = True


class Proxy:
  def __init__(self, server: subprocess.Popen[bytes]) -> None:
    assert server.stdin is not None and server.stdout is not None
    self.to_server: IO[bytes] = server.stdin
    self.from_server: IO[bytes] = server.stdout
    self.to_client: IO[bytes] = sys.stdout.buffer
    # Everything for the server, in order; None closes its stdin. One writer
    # thread, so reading the server's output never waits on its input.
    self.outbox: queue.Queue[bytes | None] = queue.Queue()
    self.lock: threading.Lock = threading.Lock()
    self.state: State = State()
    self.ids: itertools.count[int] = itertools.count(1)

  def probe(self, uri: str, version: int) -> None:
    """Ask when the analysis of `uri` at `version` is done. Holds `self.lock`."""
    request_id = f"{PROBE_ID_PREFIX}{next(self.ids)}"
    self.state.probing[uri] = version
    self.state.probes[request_id] = uri
    self.outbox.put(
      encode(
        {
          "jsonrpc": "2.0",
          "id": request_id,
          "method": "textDocument/diagnostic",
          "params": {"textDocument": {"uri": uri}},
        }
      )
    )

  # -- client to server -------------------------------------------------

  def write_to_server(self) -> None:
    try:
      while (body := self.outbox.get()) is not None:
        write_frame(self.to_server, body)
      self.to_server.close()
    except BrokenPipeError:  # the server exited first; main() reports its status
      return

  def from_client(self) -> None:
    """Client to server until the client closes its end."""
    client_in = sys.stdin.buffer
    while (body := read_frame(client_in)) is not None:
      if self.state.initialize_id is None or any(m in body for m in DOCUMENT_SYNC):
        self.track_client(body)
      else:
        self.outbox.put(body)
    self.outbox.put(None)

  def track_client(self, body: bytes) -> None:
    message = as_object(cast("Json", json.loads(body)))
    method = message.get("method")
    params = as_object(message.get("params"))
    document = as_object(params.get("textDocument"))
    uri = document.get("uri")
    version = as_version(document.get("version"))
    with self.lock:
      if method == "initialize":
        self.state.initialize_id = message.get("id")
      elif not isinstance(uri, str):
        pass
      elif (
        method in ("textDocument/didOpen", "textDocument/didChange")
        and version is not None
      ):
        # Recorded before the server sees the text: a probe answered after
        # this point is checked against the new version.
        self.state.versions[uri] = version
        self.outbox.put(body)
        if self.state.probes_supported and uri not in self.state.probing:
          self.probe(uri, version)
        return
      elif method == "textDocument/didClose":
        _ = self.state.versions.pop(uri, None)
        _ = self.state.published.pop(uri, None)
      self.outbox.put(body)

  # -- server to client -------------------------------------------------

  def run(self) -> None:
    initialized = False
    while (body := read_frame(self.from_server)) is not None:
      if PROBE_ID_PREFIX.encode() in body and self.probe_answered(body):
        continue
      if PUBLISH in body:
        self.track_publish(body)
      elif not initialized and b'"result"' in body:
        body, initialized = self.initialize_result(body)
      write_frame(self.to_client, body)

  def initialize_result(self, body: bytes) -> tuple[bytes, bool]:
    """`body` without `diagnosticProvider` if it answers initialize."""
    message = as_object(cast("Json", json.loads(body)))
    with self.lock:
      initialize_id = self.state.initialize_id
    if initialize_id is None or message.get("id") != initialize_id:
      return body, False
    capabilities = as_object(as_object(message.get("result")).get("capabilities"))
    if capabilities.pop("diagnosticProvider", None) is None:
      log("the server has no textDocument/diagnostic: start it with --preview")
    return encode(message), True

  def track_publish(self, body: bytes) -> None:
    params = as_object(as_object(cast("Json", json.loads(body))).get("params"))
    uri, diagnostics = params.get("uri"), params.get("diagnostics")
    if isinstance(uri, str) and isinstance(diagnostics, list):
      with self.lock:
        # A closed document's report is resent on reopen (resendDiagnostic).
        if uri in self.state.versions:
          self.state.published[uri] = Published(
            as_version(params.get("version")), diagnostics
          )

  def probe_answered(self, body: bytes) -> bool:
    """Handle the answer to a probe; False when `body` is not one."""
    message = as_object(cast("Json", json.loads(body)))
    request_id = message.get("id")
    if not isinstance(request_id, str) or "method" in message:
      return False
    with self.lock:
      uri = self.state.probes.pop(request_id, None)
      if uri is None:
        return False
      probed = self.state.probing.pop(uri)
      current = self.state.versions.get(uri)
      error = as_object(message.get("error"))
      if error.get("code") == METHOD_NOT_FOUND:
        self.state.probes_supported = False
        log("textDocument/diagnostic not found: start the server with --preview")
        return True
      if current is None:  # closed meanwhile
        return True
      if current != probed:
        self.probe(uri, current)
        return True
      if error:
        log(f"no analysis report for {uri} v{probed}: {error.get('message')}")
        return True
      last = self.state.published.get(uri)
      if last is None or last.version != probed:
        diagnostics = last.diagnostics if last is not None else []
        self.state.published[uri] = Published(probed, diagnostics)
        report: JsonObject = {"uri": uri, "version": probed, "diagnostics": diagnostics}
        write_frame(
          self.to_client,
          encode(
            {
              "jsonrpc": "2.0",
              "method": "textDocument/publishDiagnostics",
              "params": report,
            }
          ),
        )
    return True


def main() -> NoReturn:
  argv = sys.argv[1:]
  if not argv or argv[0] != "--" or len(argv) < 2:
    sys.exit(USAGE)
  server = subprocess.Popen(argv[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
  proxy = Proxy(server)
  threading.Thread(target=proxy.write_to_server, daemon=True).start()
  threading.Thread(target=proxy.from_client, daemon=True).start()
  try:
    proxy.run()
  finally:
    if server.poll() is None:
      server.terminate()
  # Not sys.exit: from_client may still be blocked reading stdin (a client that
  # keeps it open after `exit`), and interpreter shutdown aborts while a daemon
  # thread holds stdin's buffer lock. write_frame and log have flushed.
  os._exit(server.wait())


if __name__ == "__main__":
  main()
