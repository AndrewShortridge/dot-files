"""The ssh host enumeration (pickers.ssh_hosts) against the fixtures in scripts/tests/ssh_hosts: each directory's
`config` (none in 09-missing-config) names the hosts in its `expected.txt`."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Final

from pickers.ssh_hosts import MAX_INCLUDE_DEPTH, ssh_hosts

FIXTURES: Final = Path(__file__).parents[1] / "ssh_hosts"


class FixtureTest(unittest.TestCase):
    def test_each_fixture_names_its_expected_hosts(self) -> None:
        fixtures = sorted(path for path in FIXTURES.iterdir() if (path / "expected.txt").is_file())
        self.assertEqual(len(fixtures), 9)
        # An empty home: an Include found nowhere else is not found under ~/.ssh either.
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for fixture in fixtures:
            with self.subTest(fixture.name):
                expected = tuple((fixture / "expected.txt").read_text(encoding="utf-8").splitlines())
                self.assertEqual(ssh_hosts(fixture / "config", home), expected)


class IncludeTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.home / ".ssh").mkdir()
        self.config = self.home / "elsewhere" / "config"
        self.config.parent.mkdir()

    def test_a_relative_include_missing_beside_the_config_is_read_from_the_ssh_dir(self) -> None:
        self.config.write_text("Include work.conf\n", encoding="utf-8")
        (self.home / ".ssh" / "work.conf").write_text("Host bastion\n", encoding="utf-8")
        self.assertEqual(ssh_hosts(self.config, self.home), ("bastion",))

    def test_a_home_include_and_an_equals_sign_are_read(self) -> None:
        self.config.write_text("Include ~/.ssh/home.conf\nHost = top\n", encoding="utf-8")
        (self.home / ".ssh" / "home.conf").write_text("Host=pi\nHOST nas\n", encoding="utf-8")
        self.assertEqual(ssh_hosts(self.config, self.home), ("nas", "pi", "top"))

    def test_an_include_cycle_ends(self) -> None:
        self.config.write_text("Host loop\nInclude config\n", encoding="utf-8")
        self.assertEqual(ssh_hosts(self.config, self.home), ("loop",))

    def test_includes_deeper_than_ssh_allows_are_ignored(self) -> None:
        for depth in range(MAX_INCLUDE_DEPTH + 1):
            (self.config.parent / f"{depth}.conf").write_text(
                f"Host host-{depth}\nInclude {depth + 1}.conf\n", encoding="utf-8"
            )
        self.config.write_text("Include 0.conf\n", encoding="utf-8")
        hosts = ssh_hosts(self.config, self.home)
        self.assertIn(f"host-{MAX_INCLUDE_DEPTH - 1}", hosts)
        self.assertNotIn(f"host-{MAX_INCLUDE_DEPTH}", hosts)

    def test_bytes_that_are_not_utf8_do_not_hide_the_hosts(self) -> None:
        self.config.write_bytes(b"# caf\xe9\nHost alpha\n")
        self.assertEqual(ssh_hosts(self.config, self.home), ("alpha",))


if __name__ == "__main__":
    unittest.main()
