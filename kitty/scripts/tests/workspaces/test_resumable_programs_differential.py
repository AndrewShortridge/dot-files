"""Differential test: the Python Resumable program matcher answers every command line as ksession-rs does.

ksession-rs is the reference: its `resumable-programs --match` subcommand
answers one fixed set of command lines (agents with and without skip flags,
script runtimes, editors, viewers, unknown programs, `--flag=value` forms),
and the matcher, loaded from the generated rules file, must answer the same.
The generated file must also be what that ksession-rs prints, so a rule
changed in Rust without `make build` fails here too.

Runs the binary `cargo build` (or `make build`) left in ksession-rs's target
dir, never the installed one; skipped when neither is built.
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from typing import Final

from kitty_workspaces.resumable_programs import RULES_FILE, load_rules, resume_command

_TARGET: Final = Path(__file__).resolve().parents[2] / "ksession-rs" / "target"
COMMAND_LINES: Final[tuple[tuple[str, ...], ...]] = (
    # Agents without a skip flag.
    ("claude",),
    ("claude", "--model", "opus"),
    ("/usr/bin/claude", "fix the bug"),
    ("./claude",),
    ("opi",),
    ("/home/u/.local/bin/omp", "--model=x"),
    ("pi", "-color"),
    ("claude", "--printer"),
    ("claude", "--continue-on-error"),
    # Agents with a skip flag, alone, with a value, or as `--flag=value`.
    ("claude", "-p", "hi"),
    ("claude", "--print"),
    ("claude", "--resume=abc"),
    ("claude", "--resume", "abc"),
    ("claude", "--from-pr=12"),
    ("claude", "-c"),
    ("opi", "--session=work"),
    ("omp", "--session-id", "x"),
    ("omp", "--no-session"),
    ("pi", "--fork"),
    # Script runtimes.
    ("bun", "/home/u/.bun/bin/omp"),
    ("bun", "/home/u/.bun/bin/omp", "--print"),
    ("/usr/bin/node", "/opt/claude/cli.js"),
    ("node", "/opt/bin/claude"),
    ("node", "claude"),
    ("bun", "run", "omp"),
    ("deno", "/x/pi", "--continue=yes"),
    ("python3",),
    ("python", "-m", "http.server"),
    ("python3", "/x/hx"),
    # Editors and viewers.
    ("nvim", "kitty.conf"),
    ("/usr/bin/nvim", "-O", "a", "b"),
    ("hx",),
    ("hx", "src/main.rs"),
    ("less", "+F", "log.txt"),
    ("man", "kitty"),
    ("more", "x"),
    ("most",),
    ("pg", "x"),
    ("nvim", "ünï café", "a\nb", "$HOME"),
    # Unknown programs and odd shapes.
    ("vim", "x"),
    ("sleep", "600"),
    ("bash",),
    ("zsh", "-l"),
    ("make", "install"),
    ("--print",),
    ("claude/",),
    ("/",),
    ("",),
    (),
)


def built_ksession() -> Path | None:
    """The most recently built ksession binary of ksession-rs's target dir, debug or release."""
    built = [path for path in (_TARGET / "debug" / "ksession", _TARGET / "release" / "ksession") if path.is_file()]
    return max(built, key=lambda path: path.stat().st_mtime_ns, default=None)


class DifferentialTest(unittest.TestCase):
    binary: Path

    @classmethod
    def setUpClass(cls) -> None:
        binary = built_ksession()
        if binary is None:
            raise unittest.SkipTest(f"ksession-rs is not built: no ksession in {_TARGET}/{{debug,release}}")
        cls.binary = binary

    def ksession(self, *args: str, stdin: str = "") -> str:
        done = subprocess.run(
            [str(self.binary), *args], input=stdin, capture_output=True, text=True, check=True, timeout=10
        )
        return done.stdout

    def test_every_command_line_gets_the_same_answer_from_ksession_rs_and_the_matcher(self) -> None:
        rules = load_rules()
        stdin = "".join(json.dumps(list(argv)) + "\n" for argv in COMMAND_LINES)
        answers = [
            json.loads(line) for line in self.ksession("resumable-programs", "--match", stdin=stdin).splitlines()
        ]

        self.assertEqual(len(answers), len(COMMAND_LINES))
        for argv, answer in zip(COMMAND_LINES, answers, strict=True):
            with self.subTest(argv=argv):
                expected = None if answer is None else tuple(answer)
                self.assertEqual(resume_command(argv, rules), expected)

    def test_the_generated_rules_file_is_what_ksession_rs_prints(self) -> None:
        self.assertEqual(
            RULES_FILE.read_text(encoding="utf-8"),
            self.ksession("resumable-programs"),
            "the generated rules are stale: run `make build` in scripts/ksession-rs",
        )


if __name__ == "__main__":
    unittest.main()
