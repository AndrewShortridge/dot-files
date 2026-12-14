"""cli-lint-server.py end to end, with a fake linter.

Run: python3 test_cli_lint_server.py
"""

import json
import os
import select
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import cast

type Json = bool | int | float | str | list[Json] | dict[str, Json] | None
type JsonObject = dict[str, Json]

SERVER = Path(__file__).with_name("cli-lint-server.py")
# languages.toml's luacheck pattern.
PATTERN = (
  r"^(?P<file>.+?):(?P<line>\d+):(?P<col>\d+)-(?P<end_col>\d+): "
  r"\((?P<code>[EW]\d+)\) (?P<message>.*)$"
)
# Reports one finding in the file named by argv[1], carrying its own cwd.
FAKE_LINTER = """
import os, sys
sys.stdin.read()
print(f"{sys.argv[1]}:2:1-1: (W311) cwd={os.getcwd()}")
"""
# Records its pid in argv[1], then outlasts any test.
SLOW_LINTER = """
import sys, os, time
open(sys.argv[1], "w").write(str(os.getpid()))
time.sleep(60)
"""
TEXT = "local x = 1\nx = 2\n"
TIMEOUT_S = 10.0


class Client:
  """The server under test, spoken to over its stdio."""

  def __init__(self, linter: list[str]) -> None:
    self.process: subprocess.Popen[bytes] = subprocess.Popen(
      [
        sys.executable,
        str(SERVER),
        "--source",
        "fake",
        "--pattern",
        PATTERN,
        "--columns",
        "chars",
        "--",
        *linter,
      ],
      stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,
      stderr=subprocess.DEVNULL,
    )
    self.buffer: bytes = b""
    self.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    _ = self.receive()
    self.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

  def send(self, message: JsonObject) -> None:
    stdin = self.process.stdin
    assert stdin is not None
    body = json.dumps(message).encode()
    _ = stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    stdin.flush()

  def receive(self) -> JsonObject:
    stdout = self.process.stdout
    assert stdout is not None
    deadline = time.monotonic() + TIMEOUT_S
    while True:
      header, separator, rest = self.buffer.partition(b"\r\n\r\n")
      if separator:
        length = int(header.split(b":")[1])
        if len(rest) >= length:
          self.buffer = rest[length:]
          message = cast("Json", json.loads(rest[:length]))
          assert isinstance(message, dict)
          return message
      remaining = deadline - time.monotonic()
      if remaining <= 0:
        msg = "no message from the server"
        raise AssertionError(msg)
      ready, _, _ = select.select([stdout], [], [], remaining)
      if ready:
        chunk = os.read(stdout.fileno(), 65536)
        if not chunk:
          msg = "the server closed its stdout"
          raise AssertionError(msg)
        self.buffer += chunk

  def open(self, path: Path) -> None:
    document: JsonObject = {
      "uri": path.as_uri(),
      "languageId": "lua",
      "version": 1,
      "text": TEXT,
    }
    self.send(
      {
        "jsonrpc": "2.0",
        "method": "textDocument/didOpen",
        "params": {"textDocument": document},
      }
    )

  def diagnostics(self, path: Path) -> list[JsonObject]:
    """The next diagnostics published for `path`."""
    while True:
      message = self.receive()
      params = message.get("params")
      if (
        message.get("method") == "textDocument/publishDiagnostics"
        and isinstance(params, dict)
        and params.get("uri") == path.as_uri()
      ):
        found = params.get("diagnostics")
        assert isinstance(found, list)
        return [item for item in found if isinstance(item, dict)]

  def exit(self, *, shut_down: bool) -> int:
    """The server's exit status after `exit` (after `shutdown` if asked)."""
    if shut_down:
      self.send({"jsonrpc": "2.0", "id": 2, "method": "shutdown"})
      while self.receive().get("id") != 2:
        pass
    self.send({"jsonrpc": "2.0", "method": "exit"})
    return self.process.wait(timeout=TIMEOUT_S)

  def close(self) -> None:
    self.process.kill()
    _ = self.process.wait()
    for stream in (self.process.stdin, self.process.stdout):
      if stream is not None:
        stream.close()


def running(pid: int) -> bool:
  """Whether `pid` runs (a zombie has finished)."""
  try:
    stat = Path(f"/proc/{pid}/stat").read_text()
  except FileNotFoundError:
    return False
  return stat.rsplit(")", 1)[1].split()[0] != "Z"


class CliLintServer(unittest.TestCase):
  def workspace(self) -> Path:
    """A scratch directory holding the fake linter, removed after the test."""
    directory = tempfile.TemporaryDirectory()
    self.addCleanup(directory.cleanup)
    root = Path(directory.name).resolve()
    _ = (root / "linter.py").write_text(FAKE_LINTER)
    return root

  def client(self, linter: list[str]) -> Client:
    client = Client(linter)
    self.addCleanup(client.close)
    return client

  def fake_linter(self, root: Path) -> Client:
    return self.client([sys.executable, str(root / "linter.py"), "{file}"])

  def test_file_reached_through_a_symlink_gets_its_diagnostics(self) -> None:
    root = self.workspace()
    (root / "real").mkdir()
    (root / "link").symlink_to(root / "real")
    path = root / "link" / "init.lua"
    _ = path.write_text(TEXT)
    client = self.fake_linter(root)
    client.open(path)
    found = client.diagnostics(path)
    self.assertEqual([d.get("code") for d in found], ["W311"])
    self.assertEqual(client.exit(shut_down=True), 0)

  def test_buffer_in_a_deleted_directory_is_linted_from_its_nearest_ancestor(
    self,
  ) -> None:
    root = self.workspace()
    path = root / "gone" / "deeper" / "init.lua"
    client = self.fake_linter(root)
    client.open(path)
    found = client.diagnostics(path)
    self.assertEqual([d.get("message") for d in found], [f"cwd={root}"])
    self.assertEqual(client.exit(shut_down=True), 0)

  def test_exit_kills_a_running_lint_and_reports_the_lsp_status(self) -> None:
    root = self.workspace()
    slow = root / "slow.py"
    _ = slow.write_text(SLOW_LINTER)
    pid_file = root / "pid"
    client = self.client([sys.executable, str(slow), str(pid_file)])
    client.open(root / "init.lua")
    deadline = time.monotonic() + TIMEOUT_S
    while not pid_file.exists() or not pid_file.read_text():
      self.assertLess(time.monotonic(), deadline, "the linter never started")
      time.sleep(0.05)
    pid = int(pid_file.read_text())
    started = time.monotonic()
    self.assertEqual(client.exit(shut_down=True), 0)
    self.assertLess(time.monotonic() - started, 5, "exit waited for the lint")
    while running(pid):
      self.assertLess(time.monotonic(), deadline, "the linter outlived the server")
      time.sleep(0.05)

  def test_exit_without_shutdown_is_status_1(self) -> None:
    client = self.fake_linter(self.workspace())
    self.assertEqual(client.exit(shut_down=False), 1)


if __name__ == "__main__":
  unittest.main()
