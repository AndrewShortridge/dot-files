#!/home/andrew/miniconda3/bin/python3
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
* Exclusions. An rc's `exclude = [pattern, ...]` (fprettify's `--exclude`,
  which it applies only when walking a directory) applies to the buffer: a
  file whose name or path matches is printed back unchanged.
* Broken structure. fprettify exits 0 on code whose scopes do not close (a
  missing `end if`) and re-indents everything after it under the open scope.
  Its parser notices and says so only at debug level; those findings fail the
  run here (exit 1, nothing on stdout, the findings on stderr), so the buffer
  is left as it was and the editor shows why. Measured on 889 real files: 2
  refused, both with an `if` missing its `then`. fprettify's "unpaired bracket
  delimiters" is not one of them: it fires on valid FORMAT statements (106
  files) and only affects the alignment of that one statement.
* A fatal parse error. fprettify logs it, prints nothing and exits 0, which an
  editor takes as "the formatted file is empty". It fails the run here too.
"""

import contextlib
import fnmatch
import io
import os
import re
import sys

import configargparse
import fprettify

RC = ".fprettify.rc"

# fprettify's findings for scopes it cannot indent (debug output, level INFO)
# and its fatal errors. File is `-` because the text is stdin.
FINDING = re.compile(
  r"^(?:INFO|ERROR|CRITICAL): File -, line (\d+)\n    "
  r"(invalid scope (?:opening|closing) statement|Fatal error occured)$",
  re.MULTILINE,
)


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


def excluded(path: str, chain: list[str]) -> bool:
  """Does an rc's `exclude` match the file, as fprettify matches files when walking?"""
  parser = configargparse.ArgumentParser(default_config_files=chain)
  parser.add_argument("-e", "--exclude", action="append", default=[])
  patterns = parser.parse_known_args([])[0].exclude
  name = os.path.basename(path)
  return any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(path, p) for p in patterns)


def main(argv: list[str]) -> int:
  if len(argv) < 2 or argv[1].startswith("-"):
    sys.stderr.write(
      f"usage: {os.path.basename(argv[0])} FILE [FPRETTIFY-OPTION...] < buffer\n"
    )
    return 2
  path = os.path.abspath(argv[1])
  directory = os.path.dirname(path)
  chain = rc_files(directory)
  if excluded(path, chain):
    sys.stdout.write(sys.stdin.read())
    return 0
  # fprettify reads the rc files of its working directory's ancestors; the
  # working directory's own rc goes in as the explicit config file, which beats
  # them. A buffer whose directory does not exist yet runs from the nearest
  # existing one: the directories in between have no rc.
  while not os.path.isdir(directory):
    directory = os.path.dirname(directory)
  os.chdir(directory)
  own_rc = os.path.join(directory, RC)
  config = ["--config-file", own_rc] if chain[-1] == own_rc else []

  formatted, log = io.StringIO(), io.StringIO()
  status = 0
  with contextlib.redirect_stdout(formatted), contextlib.redirect_stderr(log):
    try:
      fprettify.run(["fprettify", *config, *argv[2:], "--debug", "-"])
    except SystemExit as stop:
      if stop.code not in (None, 0):
        status = stop.code if isinstance(stop.code, int) else 1
  if status:
    sys.stderr.write(log.getvalue())
    return status
  findings = dict.fromkeys(FINDING.findall(log.getvalue()))
  if findings:
    for line, message in findings:
      sys.stderr.write(f"line {line}: {message}\n")
    sys.stderr.write("fprettify: not formatted, the code's structure is broken there\n")
    return 1
  sys.stdout.write(formatted.getvalue())
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv))
