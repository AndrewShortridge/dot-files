"""luals-diagnostics-done.py's exit status, end to end against the fake server of
test_lsp_diagnostic_filter.py.

Run: python3 test_luals_diagnostics_done.py
"""

import unittest
from pathlib import Path

import test_lsp_diagnostic_filter as filter_tests


class ExitStatus(filter_tests.ExitStatus):
  wrapper: Path = Path(__file__).with_name("luals-diagnostics-done.py")
  flags: tuple[str, ...] = ()


if __name__ == "__main__":
  unittest.main()
