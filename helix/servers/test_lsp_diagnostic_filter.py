"""lsp-diagnostic-filter.py's capability handling and exit, end to end against a
fake server.

Run: python3 test_lsp_diagnostic_filter.py
"""

import json
import queue
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from types import TracebackType
from typing import IO, Self, cast

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type JsonObject = dict[str, Json]

FILTER = Path(__file__).with_name("lsp-diagnostic-filter.py")

CAPABILITIES: JsonObject = {
  "textDocumentSync": 2,
  "hoverProvider": True,
  "completionProvider": {"triggerCharacters": ["."]},
  "codeActionProvider": True,
  "diagnosticProvider": {"interFileDependencies": True},
}
SPELLED_OUT_SYNC: JsonObject = {
  "openClose": True,
  "change": 2,
  "save": {"includeText": False},
}

# Answers every request with the capabilities in argv[1], so a request after
# `initialize` shows whether a later answer passes untouched; a completion request
# it answers with a complete list of its params.fakeItems as labels. `fake/send`
# makes it send its params to the client, `fake/exit` exits with params.code, and
# a response it gets comes back to the client as `fake/received`.
FAKE_SERVER = """
import json, sys

def read():
  length = None
  while line := sys.stdin.buffer.readline():
    if not line.strip():
      break
    name, _, value = line.partition(b":")
    if name.lower() == b"content-length":
      length = int(value)
  return None if length is None else json.loads(sys.stdin.buffer.read(length))

def write(message):
  body = json.dumps(message).encode()
  sys.stdout.buffer.write(b"Content-Length: %d\\r\\n\\r\\n" % len(body) + body)
  sys.stdout.buffer.flush()

capabilities = json.loads(sys.argv[1])
shut_down = False
while (message := read()) is not None:
  method = message.get("method")
  if method is None:
    write({"jsonrpc": "2.0", "method": "fake/received", "params": message})
  elif method == "fake/send":
    write(message["params"])
  elif method == "fake/exit":
    sys.exit(message["params"]["code"])
  elif method == "exit":
    sys.exit(0 if shut_down else 1)
  elif method == "textDocument/completion":
    items = [{"label": label} for label in message["params"]["fakeItems"]]
    result = {"isIncomplete": False, "items": items}
    write({"jsonrpc": "2.0", "id": message["id"], "result": result})
  elif "id" in message:
    shut_down = method == "shutdown"
    result = {"capabilities": capabilities, "serverInfo": {"name": "fake"}}
    write({"jsonrpc": "2.0", "id": message["id"], "result": result})
"""


def frame(message: JsonObject) -> bytes:
  body = json.dumps(message).encode()
  return b"Content-Length: %d\r\n\r\n" % len(body) + body


def results(stdout: bytes) -> list[JsonObject]:
  """The `result` of each response in `stdout`, in order."""
  found: list[JsonObject] = []
  while stdout:
    header, _, rest = stdout.partition(b"\r\n\r\n")
    length = int(header.split(b":")[1])
    message = cast("Json", json.loads(rest[:length]))
    result = message.get("result") if isinstance(message, dict) else None
    assert isinstance(result, dict)
    found.append(result)
    stdout = rest[length:]
  return found


def run_filter(
  flags: list[str], capabilities: JsonObject = CAPABILITIES
) -> subprocess.CompletedProcess[bytes]:
  """The filter with `flags`, sent `initialize` and then one other request."""
  requests = frame(
    {
      "jsonrpc": "2.0",
      "id": 1,
      "method": "initialize",
      "params": {"capabilities": {}},
    }
  ) + frame({"jsonrpc": "2.0", "id": 2, "method": "workspace/symbol"})
  server = [sys.executable, "-c", FAKE_SERVER, json.dumps(capabilities)]
  return subprocess.run(
    [sys.executable, str(FILTER), *flags, "--", *server],
    input=requests,
    capture_output=True,
    timeout=10,
    check=False,
  )


def read_message(stream: IO[bytes]) -> JsonObject | None:
  """One message, or None at end of stream."""
  header = stream.readline()
  if not header:
    return None
  _ = stream.readline()
  message = cast("Json", json.loads(stream.read(int(header.split(b":")[1]))))
  assert isinstance(message, dict)
  return message


class Session:
  """`wrapper` around the fake server, driven one message at a time while its
  input stays open."""

  def __init__(self, wrapper: Path, flags: list[str]) -> None:
    server = [sys.executable, "-c", FAKE_SERVER, json.dumps(CAPABILITIES)]
    self.process: subprocess.Popen[bytes] = subprocess.Popen(
      [sys.executable, str(wrapper), *flags, "--", *server],
      stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,
      stderr=subprocess.PIPE,
    )
    self.messages: queue.Queue[JsonObject | None] = queue.Queue()
    threading.Thread(target=self._read, daemon=True).start()

  def _read(self) -> None:
    stdout = self.process.stdout
    assert stdout is not None
    while (message := read_message(stdout)) is not None:
      self.messages.put(message)
    self.messages.put(None)

  def send(self, message: JsonObject) -> None:
    stdin = self.process.stdin
    assert stdin is not None
    _ = stdin.write(frame(message))
    stdin.flush()

  def receive(self) -> JsonObject | None:
    """The next message to the client; None once its output ends."""
    return self.messages.get(timeout=10)

  def wait(self) -> tuple[int, bytes]:
    """(exit status, stderr), with the wrapper's input still open."""
    status = self.process.wait(timeout=10)
    stderr = self.process.stderr
    assert stderr is not None
    return status, stderr.read()

  def __enter__(self) -> Self:
    return self

  def __exit__(
    self,
    kind: type[BaseException] | None,
    error: BaseException | None,
    traceback: TracebackType | None,
  ) -> None:
    if self.process.poll() is None:
      self.process.kill()
    _ = self.process.wait()
    for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
      if stream is not None:
        stream.close()


def notification(method: str, params: JsonObject) -> JsonObject:
  return {"jsonrpc": "2.0", "method": method, "params": params}


def from_server(method: str, params: JsonObject) -> JsonObject:
  """What makes the fake server send the request `method` to the client."""
  request: JsonObject = {"jsonrpc": "2.0", "id": "r1", "method": method}
  request["params"] = params
  return notification("fake/send", request)


KEPT = ["--keep-capability", "codeActionProvider"]
KEPT += ["--keep-capability", "textDocumentSync"]
HOVER: JsonObject = {"id": "hover", "method": "textDocument/hover"}
CODE_ACTION: JsonObject = {
  "id": "action",
  "method": "textDocument/codeAction",
  "registerOptions": {"codeActionKinds": ["quickfix"]},
}
WATCHED: JsonObject = {"id": "watch", "method": "workspace/didChangeWatchedFiles"}
ANSWERED_HERE = notification(
  "fake/received", {"jsonrpc": "2.0", "id": "r1", "result": None}
)


class KeepCapability(unittest.TestCase):
  def test_initialize_answer_keeps_only_named_capabilities(self) -> None:
    flags = ["--keep-code", "^report"]
    for name in ("codeActionProvider", "textDocumentSync", "diagnosticProvider"):
      flags += ["--keep-capability", name]
    done = run_filter(flags)
    self.assertEqual(done.returncode, 0, done.stderr)
    initialized, later = results(done.stdout)
    # diagnosticProvider goes even when named: pulled diagnostics skip the filter.
    self.assertEqual(
      initialized,
      {
        "capabilities": {
          "textDocumentSync": SPELLED_OUT_SYNC,
          "codeActionProvider": True,
        },
        "serverInfo": {"name": "fake"},
      },
    )
    self.assertEqual(later["capabilities"], CAPABILITIES)

  def test_without_flag_every_capability_but_diagnostic_provider_passes(
    self,
  ) -> None:
    done = run_filter(["--keep-code", "^report"])
    self.assertEqual(done.returncode, 0, done.stderr)
    initialized, later = results(done.stdout)
    expected = {k: v for k, v in CAPABILITIES.items() if k != "diagnosticProvider"}
    expected["textDocumentSync"] = SPELLED_OUT_SYNC
    self.assertEqual(initialized["capabilities"], expected)
    self.assertEqual(later["capabilities"], CAPABILITIES)

  def test_empty_capability_name_is_a_usage_error(self) -> None:
    done = run_filter(["--keep-capability", ""])
    self.assertNotEqual(done.returncode, 0)
    self.assertIn(b"usage:", done.stderr)


class DocumentSync(unittest.TestCase):
  def test_options_and_none_pass_untouched(self) -> None:
    syncs: list[Json] = [{"openClose": True, "change": 1}, 0]
    for sync in syncs:
      with self.subTest(sync=sync):
        done = run_filter(["--keep-code", "^report"], {"textDocumentSync": sync})
        self.assertEqual(done.returncode, 0, done.stderr)
        initialized, _ = results(done.stdout)
        self.assertEqual(initialized["capabilities"], {"textDocumentSync": sync})


class VersionStamp(unittest.TestCase):
  URI: str = "file:///tmp/a.py"

  def published_version(self, session: Session) -> Json:
    """The version on the publish the fake server sends for URI now."""
    params: JsonObject = {"uri": self.URI, "diagnostics": []}
    publish = notification("textDocument/publishDiagnostics", params)
    session.send(notification("fake/send", publish))
    received = session.receive()
    assert received is not None
    sent = received.get("params")
    assert isinstance(sent, dict)
    return sent.get("version")

  def test_publish_is_stamped_only_while_unchanged_since_open_or_save(self) -> None:
    document: JsonObject = {"uri": self.URI, "version": 1, "text": ""}
    changed: JsonObject = {"uri": self.URI, "version": 2}
    with Session(FILTER, ["--keep-code", "^report"]) as session:
      session.send(notification("textDocument/didOpen", {"textDocument": document}))
      self.assertEqual(self.published_version(session), 1)
      edit: JsonObject = {"textDocument": changed, "contentChanges": []}
      session.send(notification("textDocument/didChange", edit))
      # The server may still be reporting on version 1's text.
      self.assertIsNone(self.published_version(session))
      saved: JsonObject = {"textDocument": {"uri": self.URI}}
      session.send(notification("textDocument/didSave", saved))
      self.assertEqual(self.published_version(session), 2)


class DynamicRegistration(unittest.TestCase):
  def test_registration_with_no_kept_entry_is_answered_here(self) -> None:
    with Session(FILTER, KEPT) as session:
      session.send(from_server("client/registerCapability", {"registrations": [HOVER]}))
      # Had it reached the client, it would come before the server's report.
      self.assertEqual(session.receive(), ANSWERED_HERE)

  def test_registration_keeps_only_kept_entries(self) -> None:
    with Session(FILTER, KEPT) as session:
      session.send(
        from_server(
          "client/registerCapability",
          {"registrations": [HOVER, CODE_ACTION, WATCHED]},
        )
      )
      received = session.receive()
      self.assertEqual(
        received,
        {
          "jsonrpc": "2.0",
          "id": "r1",
          "method": "client/registerCapability",
          "params": {"registrations": [CODE_ACTION, WATCHED]},
        },
      )

  def test_unregistration_keeps_only_kept_entries(self) -> None:
    unregister = "client/unregisterCapability"
    with Session(FILTER, KEPT) as session:
      session.send(from_server(unregister, {"unregisterations": [HOVER, CODE_ACTION]}))
      self.assertEqual(
        session.receive(),
        {
          "jsonrpc": "2.0",
          "id": "r1",
          "method": unregister,
          "params": {"unregisterations": [CODE_ACTION]},
        },
      )
      session.send(from_server(unregister, {"unregisterations": [HOVER]}))
      self.assertEqual(session.receive(), ANSWERED_HERE)

  def test_without_keep_capability_every_registration_passes(self) -> None:
    params: JsonObject = {"registrations": [HOVER]}
    with Session(FILTER, ["--keep-code", "^report"]) as session:
      session.send(from_server("client/registerCapability", params))
      self.assertEqual(
        session.receive(),
        {
          "jsonrpc": "2.0",
          "id": "r1",
          "method": "client/registerCapability",
          "params": params,
        },
      )


FORTRAN_URI = "file:///tmp/a.f90"
END_NAME = r"(?i)(^|[;\s])(end\s*)?(program|subroutine)\s+\w*$"
GUARDED = ["--no-complete-after", END_NAME]


class CompletionGuard(unittest.TestCase):
  """What a client whose Enter accepts the selected item (Zed) is offered."""

  def complete(
    self, session: Session, at: tuple[int, int], items: list[str]
  ) -> JsonObject:
    """The result the client gets for a completion at `at` (line, character), the
    fake server holding `items`."""
    params: JsonObject = {
      "textDocument": {"uri": FORTRAN_URI},
      "position": {"line": at[0], "character": at[1]},
      "fakeItems": list[Json](items),
    }
    session.send(
      {"jsonrpc": "2.0", "id": 9, "method": "textDocument/completion", "params": params}
    )
    received = session.receive()
    assert received is not None
    self.assertEqual(received.get("id"), 9)
    result = received.get("result")
    assert isinstance(result, dict)
    return result

  def labels(self, result: JsonObject) -> list[Json]:
    items = result.get("items")
    assert isinstance(items, list)
    return [item.get("label") for item in items if isinstance(item, dict)]

  def open(self, session: Session, text: str) -> None:
    document: JsonObject = {"uri": FORTRAN_URI, "version": 1, "text": text}
    session.send(notification("textDocument/didOpen", {"textDocument": document}))

  def test_a_number_at_the_cursor_is_answered_empty(self) -> None:
    # Zed asks on `2` and fuzzy-matched fortls's norm2: `x = 2`⏎ saved `x = norm2`.
    with Session(FILTER, GUARDED) as session:
      self.open(session, "program p\n  x = 2\n  y = 1.0e5_dp\n  z = 2_int64")
      for at in ((1, 7), (2, 14), (3, 13)):
        with self.subTest(at=at):
          result = self.complete(session, at, ["norm2", "atan2"])
          self.assertEqual(result, {"isIncomplete": True, "items": []})

  def test_incremental_change_counts_utf16_units(self) -> None:
    edit: JsonObject = {
      "range": {
        "start": {"line": 1, "character": 8},
        "end": {"line": 1, "character": 9},
      },
      "text": "2",
    }
    with Session(FILTER, GUARDED) as session:
      # The emoji is two UTF-16 units: `y` spans characters 8..9 (index 7), and
      # read as code points the edit would write `y2` instead of `2`.
      self.open(session, "program p\n  😀x = y + q\n")
      change: JsonObject = {
        "textDocument": {"uri": FORTRAN_URI, "version": 2},
        "contentChanges": [edit],
      }
      session.send(notification("textDocument/didChange", change))
      result = self.complete(session, (1, 9), ["norm2", "y2k"])
      self.assertEqual(result["items"], [], "the cursor ends `2`, a number:")

  def test_a_name_slot_pattern_is_answered_empty(self) -> None:
    # `end program p`⏎ saved `end program pack`.
    with Session(FILTER, GUARDED) as session:
      self.open(session, "program p\nend program p")
      self.assertEqual(self.labels(self.complete(session, (1, 13), ["pack"])), [])
      self.assertEqual(self.labels(self.complete(session, (0, 9), ["pack"])), [])

  def test_only_items_that_start_with_the_word_pass(self) -> None:
    # `end if`⏎ saved `end ishft`: Zed's fuzzy match, not a prefix.
    with Session(FILTER, GUARDED) as session:
      self.open(session, "  end if\n  n = Nor")
      result = self.complete(session, (0, 8), ["ishft", "iand"])
      self.assertEqual(result, {"isIncomplete": True, "items": []})
      result = self.complete(session, (1, 9), ["NORM2", "nint", "not"])
      self.assertEqual(self.labels(result), ["NORM2"])
      self.assertIs(result["isIncomplete"], True, "asked again on the next key:")

  def test_an_item_that_is_the_word_empties_the_answer(self) -> None:
    with Session(FILTER, GUARDED) as session:
      self.open(session, "  if (a) THEN")
      self.assertEqual(
        self.labels(self.complete(session, (0, 13), ["then", "thenx"])), []
      )

  def test_without_the_flag_or_after_close_the_answer_passes(self) -> None:
    with Session(FILTER, ["--keep-code", "^report"]) as session:
      self.open(session, "  x = 2")
      result = self.complete(session, (0, 7), ["norm2"])
      self.assertEqual(result, {"isIncomplete": False, "items": [{"label": "norm2"}]})
    with Session(FILTER, GUARDED) as session:
      self.open(session, "  x = 2")
      closed: JsonObject = {"textDocument": {"uri": FORTRAN_URI}}
      session.send(notification("textDocument/didClose", closed))
      result = self.complete(session, (0, 7), ["norm2"])
      self.assertEqual(result["items"], [{"label": "norm2"}], "a closed document:")


class ExitStatus(unittest.TestCase):
  """The wrapper exits with the server's status while the client's end stays open."""

  wrapper: Path = FILTER
  flags: tuple[str, ...] = ("--keep-code", "^report")

  def test_server_exits_first(self) -> None:
    with Session(self.wrapper, [*self.flags]) as session:
      session.send(notification("fake/exit", {"code": 7}))
      status, stderr = session.wait()
      self.assertEqual(status, 7, stderr)

  def test_exit_without_shutdown(self) -> None:
    with Session(self.wrapper, [*self.flags]) as session:
      session.send({"jsonrpc": "2.0", "method": "exit"})
      status, stderr = session.wait()
      self.assertEqual(status, 1, stderr)


if __name__ == "__main__":
  unittest.main()
