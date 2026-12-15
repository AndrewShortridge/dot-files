#!/usr/bin/env -S /bin/sh -c 'exec "$HOME/miniconda3/bin/python3" "$0" "$@"'
"""fprettify for an editor buffer: stdin -> stdout, configured as for FILE.

  fprettify-stdin.py FILE [FPRETTIFY-OPTION...] < buffer > formatted

Helix's `:format` (languages.toml), nvim's conform and omp's format hook run
it with the buffer's absolute path. It fixes what plain `fprettify -` gets
wrong for a buffer:

* Configuration. On stdin fprettify starts its `.fprettify.rc` search at the
  PARENT of its working directory, so the rc beside the file was skipped.
  Here the search covers the file's own directory too, as fprettify does for
  a file argument: `~/.fprettify.rc`, then every `.fprettify.rc` from the root
  down to the file's directory, the nearest one winning. Options on the
  command line beat every rc, so the house style lives in `~/.fprettify.rc`
  and a project's rc wins. (`--case` is the exception: fprettify reads it from
  the command line only.)
* Exclusions. The nearest rc's `exclude = [pattern, ...]` (fprettify's
  `--exclude`, which it applies only when walking a directory, and then only
  from the command line or `-c RC`) applies to the buffer as
  `fprettify -r . -c RC` run in that rc's directory applies it: a file whose
  name matches, or one inside a directory below there whose name or `./` path
  (`./src/vendor`) matches, is printed back unchanged. As in that walk, a
  file's own path is never matched, only its name.
* Broken structure. fprettify exits 0 on code whose scopes do not close (a
  missing `end if`) and re-indents everything after it under the open scope.
  Its parser notices and says so only at debug level; those findings fail the
  run here (exit 1, nothing on stdout, the findings on stderr), so the buffer
  is left as it was and the editor shows why. Measured on 889 real files: 2
  refused, both with an `if` missing its `then`. fprettify's "unpaired bracket
  delimiters" is not one of them: it fires on valid FORMAT statements (106
  files) and only affects the alignment of that one statement.
* A fatal parse error. fprettify logs it, prints nothing and exits 0, which an
  editor takes as "the formatted file is empty". It fails the run here too,
  with the reason from the end of the traceback fprettify logs.
* Not UTF-8. fprettify reads stdin as UTF-8 and dies with a traceback on
  any other bytes; here that is a refusal naming the first bad byte.
* Runaway regexes. Some of fprettify's patterns take time exponential in the
  line. The one valid code hits (long numbers under `--case`) is replaced by
  an equivalent linear one; the rest are cut off by a CPU-time bound that
  fails the run like broken structure does, so an editor never waits on a
  hang. CPU time, not wall time: a valid file is not refused because the
  machine is busy.
"""

import contextlib
import fnmatch
import io
import os
import re
import signal
import sys
import traceback
from types import FrameType, TracebackType

import configargparse
import fprettify

RC = ".fprettify.rc"

# fprettify's findings for scopes it cannot indent (debug output, level INFO)
# and its fatal errors, whose logged traceback ends in `Exception: reason`.
# File is `-` because the text is stdin.
FATAL = "Fatal error occured"
FINDING = re.compile(
  r"^(?:INFO|ERROR|CRITICAL): File -, line (\d+)\n    "
  rf"(invalid scope (?:opening|closing) statement|{FATAL})$"
  r"(?:\nTraceback \(most recent call last\):\n(?:[ \t].*\n)*[\w.]+: *(.*)$)?",
  re.MULTILINE,
)

# fprettify 0.3.7 (master too, 2026-12) checks every number of a `--case` run
# against F90_CONSTANTS_TYPES_RE, `(NUMBER)*_(kind)`: a run of n digits splits
# into numbers 2^n ways, all tried before the match fails, so each digit
# doubles the time. `x = 3.14159265358979323846264338327950288_dp` never ends;
# 15-digit literals cost 50 ms each (a 16 KB file of them: 9 s). LINEAR_NUMBERS
# is the same language read once, possessively: within a run of signs, digits
# and dots each `.` owns a digit beside it (the left one when free) and each
# sign starts a number; an exponent letter needs a number on both sides, so a
# run between two letters holds two numbers (not `d`, `d.`, `.d`, signed or
# not). Equal to upstream span for span on all 3.8M strings of up to 7 of
# `1.+-eD_` before 4 kind tails, and on every string of up to 10 of `1.+e`.
# Delete when upstream's pattern stops starting with NUMBERS.
NUMBERS = "(" + fprettify.F90_NUMBER_ALL_RE + ")*"
DIGITS = r"(?:[-+]?[0-9])++"
RUN = rf"(?:{DIGITS}(?:\.|[-+]\.[0-9])|[-+]?\.[0-9])*+(?:{DIGITS})?+"
OUTER_RUN = r"(?=[-+.0-9])" + RUN
INNER_RUN = r"(?![-+]?(?:[0-9]\.?|\.[0-9])[eEdD])" + OUTER_RUN
LINEAR_NUMBERS = rf"(?:{OUTER_RUN}(?:[eEdD]{INNER_RUN})*[eEdD]{OUTER_RUN}|{RUN})"

# The CPU-time bound: 2 s plus 1 s per 10 KB, over 3 times the slowest whole
# run on 430 real files (29 KB/s start to exit among those over 4 KB; none over
# 1.2 s once LINEAR_NUMBERS is in), plus (L / 8 KB)^2 s for the longest
# statement of L characters, continuation lines joined: fprettify's cost is
# quadratic in it, 4.3e-9 s * L^2 (0.21 s at 4 KB, 4.7 s at 33 KB, 18.2 s at
# 65 KB; CHARMM's fullkern.F90, a 1,353-line 52 KB statement in 238 KB, takes
# 17 s), which 1 / 8 KB^2 covers 3.6 times. What it still cuts off:
# fparse_utils.VAR_DECL_RE nests `[^()]+` in `*` inside a declaration's
# parentheses, so a declaration whose parentheses do not close (or nest four
# deep) backtracks exponentially, as in
#   real(kind=selected_real_kind(15, 307) :: x   (over 60 s for this line)
# Delete with VAR_DECL_RE fixed upstream and no other runaway left.
BOUND_S = 2.0
CHARS_PER_S = 10_000.0
STATEMENT_CHARS = 8_000.0
# A line continued by a trailing `&`, a comment after it allowed. A `&` that
# ends a comment counts too: a longer statement only widens the bound.
CONTINUED = re.compile(r"&[ \t]*(?:![^\n]*)?$")


class Overrun(Exception):
  """fprettify ran past the CPU-time bound."""


def overrun(_signum: int, _frame: FrameType | None) -> None:
  raise Overrun


def rc_files(directory: str) -> list[str]:
  """fprettify's config chain for a file in `directory`, lowest priority first."""
  found = []
  while True:
    candidate = os.path.join(directory, RC)
    if os.path.isfile(candidate):
      found.insert(0, candidate)
    parent = os.path.dirname(directory)
    if parent == directory:
      return ["~/" + RC, *found]
    directory = parent


def exclusion(chain: list[str]) -> tuple[str, list[str]]:
  """(directory, patterns) of the nearest rc in `chain` that sets `exclude`: of
  several rcs configargparse takes the nearest one's list whole."""
  for rc in reversed(chain):
    parser = configargparse.ArgumentParser(default_config_files=[rc])
    parser.add_argument("-e", "--exclude", action="append", default=[])
    patterns: list[str] = parser.parse_known_args([])[0].exclude
    if patterns:
      return os.path.dirname(os.path.expanduser(rc)), patterns
  return "", []


def excluded(path: str, chain: list[str]) -> bool:
  """Does an rc's `exclude` match the file, as `fprettify -r . -c RC` run in
  that rc's directory does: the file by its name, each directory below there
  by its name or its path from `.`?"""
  root, patterns = exclusion(chain)
  if not patterns:
    return False

  def matches(name: str) -> bool:
    return any(fnmatch.fnmatch(name, p) for p in patterns)

  if matches(os.path.basename(path)):
    return True
  walked = "."
  for name in os.path.relpath(os.path.dirname(path), root).split(os.sep):
    # The rc's own directory, or one not below it: the walk tests neither.
    if name in (".", ".."):
      return False
    walked = os.path.join(walked, name)
    if matches(name) or matches(walked):
      return True
  return False


def linear_numbers() -> None:
  """Swap fprettify's exponential number pattern for LINEAR_NUMBERS."""
  slow = fprettify.F90_CONSTANTS_TYPES_RE
  if slow.pattern.startswith(NUMBERS):
    fprettify.F90_CONSTANTS_TYPES_RE = re.compile(
      LINEAR_NUMBERS + slow.pattern.removeprefix(NUMBERS), slow.flags
    )


def longest_statement(text: str) -> int:
  """Characters in the longest statement of `text`, its continuation lines
  joined."""
  longest = run = 0
  for line in text.split("\n"):
    run += len(line) + 1
    if not CONTINUED.search(line):
      longest = max(longest, run)
      run = 0
  return max(longest, run)


def cpu_bound_s(text: str) -> float:
  """The CPU seconds fprettify gets for `text` before it counts as stuck."""
  statement = longest_statement(text) / STATEMENT_CHARS
  return BOUND_S + len(text) / CHARS_PER_S + statement * statement


def run_fprettify(text: str, args: list[str], bound_s: float) -> tuple[int, str, str]:
  """fprettify `args` on `text`: its exit status, output and log. Raises
  Overrun after `bound_s` of CPU time; SIGPROF interrupts a regex match too."""
  formatted, log = io.StringIO(), io.StringIO()
  status = 0
  sys.stdin = io.StringIO(text)
  signal.signal(signal.SIGPROF, overrun)
  signal.setitimer(signal.ITIMER_PROF, bound_s)
  try:
    with contextlib.redirect_stdout(formatted), contextlib.redirect_stderr(log):
      fprettify.run(["fprettify", *args, "--debug", "-"])
  except SystemExit as stop:
    if stop.code not in (None, 0):
      status = stop.code if isinstance(stop.code, int) else 1
  finally:
    signal.setitimer(signal.ITIMER_PROF, 0)
  return status, formatted.getvalue(), log.getvalue()


def utf8(data: bytes) -> str | None:
  """`data` as text with universal newlines, as fprettify reads stdin; None
  once the refusal names where it stops being UTF-8."""
  try:
    text = data.decode()
  except UnicodeDecodeError as bad:
    line = data.count(b"\n", 0, bad.start) + 1
    sys.stderr.write(
      f"line {line}: byte 0x{data[bad.start]:02x} at offset {bad.start} is not UTF-8\n"
      "fprettify: not formatted, the buffer is not UTF-8 text\n"
    )
    return None
  return text.replace("\r\n", "\n").replace("\r", "\n")


def stuck_line(trace: TracebackType | None) -> int | None:
  """The last input line fprettify had read: its InputStream's `line_nr`."""
  line = None
  for frame, _ in traceback.walk_tb(trace):
    reached = getattr(frame.f_locals.get("stream"), "line_nr", None)
    if isinstance(reached, int):
      line = reached
  return line


def main(argv: list[str]) -> int:
  if len(argv) < 2 or argv[1].startswith("-"):
    sys.stderr.write(
      f"usage: {os.path.basename(argv[0])} FILE [FPRETTIFY-OPTION...] < buffer\n"
    )
    return 2
  path = os.path.abspath(argv[1])
  directory = os.path.dirname(path)
  chain = rc_files(directory)
  data = sys.stdin.buffer.read()
  if excluded(path, chain):
    sys.stdout.buffer.write(data)
    return 0
  text = utf8(data)
  if text is None:
    return 1
  # fprettify reads the rc files of its working directory's ancestors; the
  # working directory's own rc goes in as the explicit config file, which beats
  # them. A buffer whose directory does not exist yet runs from the nearest
  # existing one: the directories in between have no rc.
  while not os.path.isdir(directory):
    directory = os.path.dirname(directory)
  os.chdir(directory)
  own_rc = os.path.join(directory, RC)
  config = ["--config-file", own_rc] if chain[-1] == own_rc else []

  linear_numbers()
  bound_s = cpu_bound_s(text)
  try:
    status, formatted, log = run_fprettify(text, [*config, *argv[2:]], bound_s)
  except Overrun as stop:
    line = stuck_line(stop.__traceback__)
    if line is not None:
      sys.stderr.write(f"line {line}: fprettify got stuck here\n")
    sys.stderr.write(
      f"fprettify: not formatted, still running after {bound_s:.1f} s of CPU time\n"
    )
    return 1
  if status:
    sys.stderr.write(log)
    return status
  findings = dict.fromkeys(FINDING.findall(log))
  if findings:
    for line, message, reason in findings:
      because = f": {reason.strip()}" if reason else ""
      sys.stderr.write(f"line {line}: {message}{because}\n")
    fatal = any(message == FATAL for _, message, _ in findings)
    why = "it failed" if fatal else "the code's structure is broken"
    sys.stderr.write(f"fprettify: not formatted, {why} there\n")
    return 1
  sys.stdout.write(formatted)
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv))
