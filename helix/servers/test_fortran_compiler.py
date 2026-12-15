"""fortran-compiler.py end to end: every suffix is compiled in its own form.

Run: python3 test_fortran_compiler.py   (needs conda's gfortran)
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

SERVER = Path(__file__).with_name("fortran-compiler.py")
GFORTRAN = Path("/home/andrew/miniconda3/bin/gfortran")
TIMEOUT_S = 30.0
SEVERITY_ERROR = 1

# Fixed form: a column-1 comment and a column-6 continuation, both errors if
# read as free form. The one real error is on line 5 (0-based).
FIXED = """\
C     comment
      program p
      implicit none
      integer i
      i = 1 +
     &    undefined_thing
      end
"""
FIXED_CPP = """\
#define X undefined_thing
      program p
      implicit none
      integer i
      i = X
      end
"""
# Free form: `program` in columns 1-5 is an error if read as fixed form. The
# one real error is on line 3.
FREE = """\
program p
  implicit none
  integer :: i
  i = undefined_thing
end program p
"""
FREE_CPP = """\
#define X undefined_thing
program p
  implicit none
  integer :: i
  i = X
end program p
"""
# A compiler that knows no suffix: GNU by its --version, it compiles nothing.
NOT_COMPILING = """\
import sys
if "--version" in sys.argv:
  print("GNU Fortran (fake) 1.0")
else:
  print(f"gfortran: warning: {sys.argv[-1]}: linker input file unused because "
        "linking not done", file=sys.stderr)
"""
# A compiler that reports the first line of the file it compiled as an error
# on line 1, and whose compiles wait for a `release` file beside it once it has
# made a `started` one, and make a `finished` one once they have read the file.
GATED = """\
import sys, time
from pathlib import Path
if "--version" in sys.argv:
  print("GNU Fortran (fake) 1.0")
  sys.exit()
here = Path(sys.argv[0]).parent
(here / "started").touch()
while not (here / "release").exists():
  time.sleep(0.01)
first = Path(sys.argv[-1]).read_text().splitlines()[0]
print(f"{sys.argv[-1]}:1:1: Error: read {first}", file=sys.stderr)
(here / "finished").touch()
"""


class Client:
  """The server under test, spoken to over its stdio."""

  def __init__(self, root: Path, compiler: Path | str, home: Path | None) -> None:
    env = {**os.environ, "XDG_CACHE_HOME": str(root / ".cache")}
    if home is not None:
      env["HOME"] = str(home)
    self.process: subprocess.Popen[bytes] = subprocess.Popen(
      [sys.executable, str(SERVER)],
      stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,
      stderr=subprocess.DEVNULL,
      env=env,
    )
    self.buffer: bytes = b""
    options: JsonObject = {"compilers": [str(compiler)], "flags": {"gnu": ["-Wall"]}}
    params: JsonObject = {
      "rootUri": root.as_uri(),
      "initializationOptions": options,
      "capabilities": {},
    }
    self.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params})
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

  def errors(self, path: Path, language_id: str) -> list[tuple[int, str]]:
    """The line and message of each error published for `path`, opened as
    `language_id`."""
    document: JsonObject = {
      "uri": path.as_uri(),
      "languageId": language_id,
      "version": 1,
      "text": path.read_text(),
    }
    self.send(
      {
        "jsonrpc": "2.0",
        "method": "textDocument/didOpen",
        "params": {"textDocument": document},
      }
    )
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
        return [error_of(item) for item in found if is_error(item)]

  def notify(self, method: str, params: JsonObject) -> None:
    self.send({"jsonrpc": "2.0", "method": method, "params": params})

  def sync(self) -> None:
    """Return once the server has read every message sent before: it answers
    an unknown request in order."""
    self.send({"jsonrpc": "2.0", "id": "sync", "method": "test/sync"})
    while self.receive().get("id") != "sync":
      pass

  def published(self, path: Path) -> tuple[Json, list[str]]:
    """The version and the messages of the next publish for `path`."""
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
        return params.get("version"), [error_of(item)[1] for item in found]

  def close(self) -> None:
    self.process.kill()
    _ = self.process.wait()
    for stream in (self.process.stdin, self.process.stdout):
      if stream is not None:
        stream.close()


def is_error(diagnostic: Json) -> bool:
  return isinstance(diagnostic, dict) and diagnostic.get("severity") == SEVERITY_ERROR


def error_of(diagnostic: Json) -> tuple[int, str]:
  assert isinstance(diagnostic, dict)
  diagnostic_range = diagnostic.get("range")
  assert isinstance(diagnostic_range, dict)
  start = diagnostic_range.get("start")
  assert isinstance(start, dict)
  line, message = start.get("line"), diagnostic.get("message")
  assert isinstance(line, int)
  assert isinstance(message, str)
  return line, message


class FortranCompiler(unittest.TestCase):
  def workspace(self) -> Path:
    """A scratch project (with its own module cache), removed after the test."""
    directory = tempfile.TemporaryDirectory()
    self.addCleanup(directory.cleanup)
    root = Path(directory.name).resolve()
    (root / ".git").mkdir()
    return root

  def client(
    self, root: Path, compiler: Path | str = GFORTRAN, home: Path | None = None
  ) -> Client:
    client = Client(root, compiler, home)
    self.addCleanup(client.close)
    return client

  def assert_one_error(
    self, client: Client, path: Path, language_id: str, line: int
  ) -> None:
    errors = client.errors(path, language_id)
    self.assertEqual([found for found, _ in errors], [line], errors)
    self.assertIn("undefined_thing", errors[0][1])

  @unittest.skipUnless(GFORTRAN.exists(), "conda's gfortran is not installed")
  def test_every_suffix_is_compiled_in_its_form(self) -> None:
    root = self.workspace()
    client = self.client(root)
    cases = [
      ("legacy.f77", FIXED, "fortran_fixed", 5),
      ("legacy.F77", FIXED_CPP, "fortran_fixed", 4),
      ("modern.f18", FREE, "fortran", 3),
      ("modern.F18", FREE_CPP, "fortran", 4),
      # The suffix alone decides: nvim's languageId is `fortran` for both forms.
      ("legacy.ftn", FIXED, "fortran", 5),
    ]
    for name, text, language_id, line in cases:
      with self.subTest(name):
        path = root / name
        _ = path.write_text(text)
        self.assert_one_error(client, path, language_id, line)

  @unittest.skipUnless(GFORTRAN.exists(), "conda's gfortran is not installed")
  def test_unknown_suffix_is_compiled_in_the_form_the_client_names(self) -> None:
    root = self.workspace()
    client = self.client(root)
    for name, text, language_id, line in [
      ("legacy.src", FIXED, "fortran_fixed", 5),
      ("modern.src", FREE, "fortran", 3),
    ]:
      with self.subTest(name):
        path = root / name
        _ = path.write_text(text)
        self.assert_one_error(client, path, language_id, line)

  def not_compiling_compiler(self, root: Path) -> Path:
    compiler = root / "gfortran"
    _ = compiler.write_text(f"#!{sys.executable}\n{NOT_COMPILING}")
    compiler.chmod(0o755)
    return compiler

  def test_a_file_the_compiler_did_not_compile_is_an_error(self) -> None:
    root = self.workspace()
    compiler = self.not_compiling_compiler(root)
    path = root / "modern.f90"
    _ = path.write_text(FREE)
    errors = self.client(root, compiler).errors(path, "fortran")
    self.assertEqual(len(errors), 1, errors)
    self.assertIn("linker input file unused", errors[0][1])

  def test_a_compiler_named_with_a_tilde_is_found_under_home(self) -> None:
    root = self.workspace()
    compiler = self.not_compiling_compiler(root)
    path = root / "modern.f90"
    _ = path.write_text(FREE)
    client = self.client(root, f"~/{compiler.name}", home=root)
    errors = client.errors(path, "fortran")
    self.assertEqual(len(errors), 1, errors)
    self.assertIn("linker input file unused", errors[0][1])

  def gated_compiler(self, root: Path) -> Path:
    compiler = root / "bin" / "gfortran"
    compiler.parent.mkdir()
    _ = compiler.write_text(f"#!{sys.executable}\n{GATED}")
    compiler.chmod(0o755)
    return compiler

  def wait_for(self, path: Path) -> None:
    deadline = time.monotonic() + TIMEOUT_S
    while not path.exists():
      self.assertLess(time.monotonic(), deadline, f"no {path.name}")
      time.sleep(0.01)

  def open_document(self, client: Client, path: Path, text: str) -> None:
    document: JsonObject = {"uri": path.as_uri(), "languageId": "fortran"}
    document["version"] = 1
    document["text"] = text
    client.notify("textDocument/didOpen", {"textDocument": document})

  def test_publish_carries_the_version_of_the_text_compiled(self) -> None:
    root = self.workspace()
    compiler = self.gated_compiler(root)
    path = root / "modern.f90"
    _ = path.write_text("! v1\n")
    uri = path.as_uri()
    client = self.client(root, compiler)
    self.open_document(client, path, "! v1\n")
    self.wait_for(compiler.parent / "started")
    # While version 1 compiles, versions 2 to 4 are saved in a burst and
    # version 5 typed unsaved: the compile reads version 4's text.
    for version in (2, 3, 4):
      text = f"! v{version}\n"
      _ = path.write_text(text)
      changed: JsonObject = {"uri": uri, "version": version}
      client.notify(
        "textDocument/didChange", {"textDocument": changed, "contentChanges": []}
      )
      client.notify(
        "textDocument/didSave", {"textDocument": {"uri": uri}, "text": text}
      )
    typed: JsonObject = {"uri": uri, "version": 5}
    client.notify(
      "textDocument/didChange", {"textDocument": typed, "contentChanges": []}
    )
    client.sync()
    (compiler.parent / "release").touch()
    self.assertEqual(client.published(path), (4, ["read ! v4"]))

  def test_an_unsaved_buffer_is_not_stamped_with_the_text_on_disk(self) -> None:
    root = self.workspace()
    compiler = self.gated_compiler(root)
    path = root / "modern.f90"
    _ = path.write_text("! on disk\n")
    uri = path.as_uri()
    client = self.client(root, compiler)
    # Zed reopens a buffer with unsaved edits: version 1 is not the file.
    self.open_document(client, path, "! unsaved\n")
    (compiler.parent / "release").touch()
    self.wait_for(compiler.parent / "finished")
    _ = path.write_text("! unsaved\n")
    client.notify(
      "textDocument/didSave", {"textDocument": {"uri": uri}, "text": "! unsaved\n"}
    )
    self.assertEqual(client.published(path), (1, ["read ! unsaved"]))

  def test_line_endings_do_not_stop_the_stamp(self) -> None:
    root = self.workspace()
    compiler = self.gated_compiler(root)
    (compiler.parent / "release").touch()
    path = root / "modern.f90"
    _ = path.write_bytes(b"! crlf\r\nend\r\n")
    client = self.client(root, compiler)
    # Zed sends a CRLF file's text with LF line ends.
    self.open_document(client, path, "! crlf\nend\n")
    self.assertEqual(client.published(path), (1, ["read ! crlf"]))


if __name__ == "__main__":
  unittest.main()
