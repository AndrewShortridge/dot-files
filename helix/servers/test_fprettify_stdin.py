"""fprettify-stdin.py on fprettify's runaway regexes: never a hang.

Run: python3 test_fprettify_stdin.py   (needs conda's fprettify)
"""

import importlib.util
import itertools
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import ModuleType
from unittest import mock

WRAPPER = Path(__file__).with_name("fprettify-stdin.py")
# The editors' options, with the indent pinned against ~/.fprettify.rc.
OPTIONS = ["-i", "2", "--case", "1", "1", "1", "1"]
# Startup and teardown on top of the wrapper's own bound for a small buffer.
SLACK_S = 3.0

# A declaration whose parentheses do not close: fprettify's VAR_DECL_RE takes
# over 60 s on its line 2 alone, doubling with each character of the name.
RUNAWAY = """\
program p
  real(kind=selected_real_kind(15, 307) :: x
end program p
"""
# Long literals under --case: upstream's number pattern doubles its time per
# digit, so these never finish there.
LITERALS = """\
program p
  integer, parameter :: dp = kind(1.0d0)
  REAL(DP) :: X = 3.14159265358979323846264338327950288_DP
  real :: y(1)
  DATA y / 3.1415926535897932384626433832795028841971693993751058209749445923078164062D0 /
  Y = 1.0E+12345678901234567890123456789_C_DOUBLE*X
end program p
"""
LITERALS_FORMATTED = """\
program p
  integer, parameter :: dp = kind(1.0d0)
  real(DP) :: X = 3.14159265358979323846264338327950288_dp
  real :: y(1)
  data y/3.1415926535897932384626433832795028841971693993751058209749445923078164062d0/
  Y = 1.0e+12345678901234567890123456789_c_double*X
end program p
"""


def load_wrapper() -> ModuleType:
  spec = importlib.util.spec_from_file_location("fprettify_stdin", WRAPPER)
  assert spec is not None
  assert spec.loader is not None
  module = importlib.util.module_from_spec(spec)
  spec.loader.exec_module(module)
  return module


def format_at(path: Path, data: bytes) -> subprocess.CompletedProcess[bytes]:
  """The wrapper on `data` as the buffer of `path`."""
  return subprocess.run(
    [str(WRAPPER), str(path), *OPTIONS],
    input=data,
    capture_output=True,
    timeout=60,
    check=False,
  )


def run(data: bytes) -> tuple[subprocess.CompletedProcess[bytes], float]:
  """The wrapper on `data` as a buffer in a fresh directory, and its time."""
  with tempfile.TemporaryDirectory() as root:
    start = time.monotonic()
    done = format_at(Path(root) / "f.f90", data)
    return done, time.monotonic() - start


class Runaway(unittest.TestCase):
  def test_cut_off_at_the_bound(self) -> None:
    wrapper = load_wrapper()
    done, elapsed = run(RUNAWAY.encode())
    self.assertEqual(done.returncode, 1)
    self.assertEqual(done.stdout, b"")
    bound_s = wrapper.cpu_bound_s(RUNAWAY)
    self.assertEqual(
      done.stderr.decode(),
      "line 2: fprettify got stuck here\n"
      f"fprettify: not formatted, still running after {bound_s:.1f} s of CPU time\n",
    )
    self.assertLess(elapsed, bound_s + SLACK_S)

  def test_time_spent_waiting_is_not_counted(self) -> None:
    # A busy machine leaves fprettify waiting for a CPU: only its own CPU time
    # counts toward the bound.
    wrapper = load_wrapper()
    with (
      mock.patch.object(
        wrapper.fprettify, "run", side_effect=lambda _args: time.sleep(0.5)
      ),
      mock.patch.object(sys, "stdin"),
    ):
      self.assertEqual(wrapper.run_fprettify("", [], 0.2), (0, "", ""))

  def test_long_continued_statement_formats(self) -> None:
    # fprettify's time is quadratic in a statement's length: this 45 KB one
    # (as CHARMM's fullkern.F90 has a 52 KB one) takes about 9 s of CPU.
    terms = "\n".join(
      f"9.0d0*kerval({k % 300 + 1})*kerval({k % 7 + 2})*kerval({k % 50 + 40})+&"
      for k in range(1100)
    )
    text = f"program p\nener=ener+(&\n{terms}\n0.0d0)\nend program p\n"
    done, _ = run(text.encode())
    self.assertEqual((done.returncode, done.stderr), (0, b""))

  def test_long_literals_format(self) -> None:
    done, elapsed = run(LITERALS.encode())
    self.assertEqual((done.returncode, done.stderr), (0, b""))
    self.assertEqual(done.stdout.decode(), LITERALS_FORMATTED)
    self.assertLess(elapsed, SLACK_S)


class Exclude(unittest.TestCase):
  UNFORMATTED: bytes = b"program p\nx=1\nend program p\n"

  def test_directory_name_excludes_as_fprettify_walk_does(self) -> None:
    # As `fprettify -r . -e vendor` run in the rc's directory, itself named
    # vendor here: it tests the directories below, never the one it starts in.
    with tempfile.TemporaryDirectory() as temporary:
      root = Path(temporary) / "vendor"
      root.mkdir()
      _ = (root / ".fprettify.rc").write_text("exclude = vendor\n")
      for relative, excluded in [
        ("src/vendor/lib/f.f90", True),
        ("vendor/f.f90", True),
        ("src/f.f90", False),
        ("f.f90", False),
      ]:
        with self.subTest(relative):
          done = format_at(root / relative, self.UNFORMATTED)
          self.assertEqual((done.returncode, done.stderr), (0, b""))
          self.assertEqual(done.stdout == self.UNFORMATTED, excluded, done.stdout)


class FatalError(unittest.TestCase):
  def test_reason_reported(self) -> None:
    done, _ = run(b"program p\n  x = 1\n!&>\nend program p\n")
    self.assertEqual(done.returncode, 1)
    self.assertEqual(done.stdout, b"")
    self.assertEqual(
      done.stderr.decode(),
      "line 3: Fatal error occured: Wrong usage of formatting-specific "
      "directives '&', '!&', '!&<' or '!&>'.\n"
      "fprettify: not formatted, it failed there\n",
    )


class Encoding(unittest.TestCase):
  def test_not_utf8_refused(self) -> None:
    latin1 = "program p\n  ! café\nend program p\n".encode("latin-1")
    done, _ = run(latin1)
    self.assertEqual(done.returncode, 1)
    self.assertEqual(done.stdout, b"")
    self.assertEqual(
      done.stderr.decode(),
      "line 2: byte 0xe9 at offset 17 is not UTF-8\n"
      "fprettify: not formatted, the buffer is not UTF-8 text\n",
    )

  def test_crlf_read_as_lines(self) -> None:
    # Universal newlines, as fprettify reads stdin itself.
    done, _ = run(LITERALS.replace("\n", "\r\n").encode())
    self.assertEqual((done.returncode, done.stderr), (0, b""))
    self.assertEqual(done.stdout.decode(), LITERALS_FORMATTED)


class LinearNumbers(unittest.TestCase):
  def test_upstream_pattern_still_replaced(self) -> None:
    # Fails once upstream changes the pattern: then check it for the runaway
    # and delete LINEAR_NUMBERS.
    wrapper = load_wrapper()
    wrapper.linear_numbers()
    pattern = wrapper.fprettify.F90_CONSTANTS_TYPES_RE.pattern
    self.assertTrue(pattern.startswith(wrapper.LINEAR_NUMBERS))

  def test_same_matches_as_upstream(self) -> None:
    wrapper = load_wrapper()
    slow = wrapper.fprettify.F90_CONSTANTS_TYPES_RE
    wrapper.linear_numbers()
    fast = wrapper.fprettify.F90_CONSTANTS_TYPES_RE
    wrapper.fprettify.F90_CONSTANTS_TYPES_RE = slow
    for length in range(7):
      for chars in itertools.product("1.+-eD_", repeat=length):
        for tail in ("_c_int", "_wp", "", "_C_INT8_T x"):
          text = "".join(chars) + tail
          expected, found = slow.match(text), fast.match(text)
          self.assertEqual(
            expected and expected.span(), found and found.span(), repr(text)
          )


if __name__ == "__main__":
  unittest.main()
