"""Resumable programs: which windows a Workspace snapshot starts again, with which command line, and which are shells."""

from __future__ import annotations

import io
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Final

from kitty_workspaces.kitty_objects import KittyObjectReader
from kitty_workspaces.kitty_read import WindowReports
from kitty_workspaces.ls_reader import LsReader
from kitty_workspaces.resumable_programs import (
    NO_RESUMABLE_PROGRAMS,
    RULES_FILE,
    RulesError,
    coding_agent,
    command_argv,
    load_rules,
    parse_rules,
    resume_command,
)
from kitty_workspaces.snapshot_fakes import FakeChild, FakeKittyBoss, FakeMainLoop, kitty_boss, kitty_tab
from kitty_workspaces.snapshot_files import SnapshotFiles
from kitty_workspaces.snapshot_pass import SnapshotKeeper
from kitty_workspaces.snapshot_writer import TabCapture, WindowCapture, snapshot_text
from kitty_workspaces.transports import BossTransport

# The generated rules ksession-rs writes beside the kitty config: the set under test is ksession's own.
RULES: Final = load_rules()


def resumed(*argv: str) -> tuple[str, ...] | None:
    return resume_command(argv, RULES)


def launches(text: str) -> list[list[str]]:
    """The program of every launch line, as kitty splits it: the words after `--`; [] for a shell."""
    found: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("launch"):
            words = shlex.split(line)
            found.append(words[words.index("--") + 1 :] if "--" in words else [])
    return found


def tab(*windows: WindowCapture) -> TabCapture:
    return TabCapture(
        title=None,
        layout="tall",
        enabled_layouts=("tall",),
        layout_state="{}",
        windows=windows,
        active_window=0,
        last_focused_at=0.0,
    )


class MatcherTest(unittest.TestCase):
    def test_the_generated_rules_file_is_there_and_readable(self) -> None:
        self.assertIsNot(RULES, NO_RESUMABLE_PROGRAMS, f"{RULES_FILE} did not load: run `make build` in ksession-rs")

    def test_an_agent_without_a_skip_flag_comes_back_with_its_resume_flag(self) -> None:
        self.assertEqual(resumed("claude"), ("claude", "--continue"))
        self.assertEqual(
            resumed("/home/u/.local/bin/opi", "--model", "x"), ("/home/u/.local/bin/opi", "--model", "x", "--continue")
        )

    def test_an_agent_with_a_skip_flag_in_either_form_comes_back_unchanged(self) -> None:
        for argv in (
            ("claude", "--print", "hi"),
            ("claude", "-p"),
            ("omp", "--session=abc"),
            ("omp", "--session", "abc"),
            ("pi", "--no-session"),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(resumed(*argv), argv)

    def test_a_flag_that_only_starts_like_a_skip_flag_does_not_skip(self) -> None:
        self.assertEqual(resumed("claude", "--printer"), ("claude", "--printer", "--continue"))

    def test_a_script_runtime_is_looked_past_to_its_script_only(self) -> None:
        self.assertEqual(resumed("bun", "/home/u/.bun/bin/omp"), ("bun", "/home/u/.bun/bin/omp", "--continue"))
        self.assertIsNone(resumed("node", "claude"))
        self.assertIsNone(resumed("bun", "run", "omp"))
        self.assertIsNone(resumed("python3"))

    def test_editors_and_viewers_come_back_unchanged(self) -> None:
        for argv in (
            ("nvim", "kitty.conf"),
            ("/usr/bin/hx", "src/main.rs"),
            ("less", "+F", "log.txt"),
            ("man", "kitty"),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(resumed(*argv), argv)

    def test_any_other_program_is_a_shell(self) -> None:
        for argv in ((), ("sleep", "600"), ("bash",), ("vim", "x"), ("make", "install"), ("",)):
            with self.subTest(argv=argv):
                self.assertIsNone(resumed(*argv))


class CodingAgentTest(unittest.TestCase):
    """Which coding agent a command line runs, for the Agent picker's coding agents at rest."""

    def test_a_coding_agent_is_named_by_its_programs_basename_whatever_its_flags(self) -> None:
        cases = {
            ("claude",): "claude",
            ("omp",): "omp",
            ("/home/u/.local/bin/opi", "--model", "x"): "opi",
            ("claude", "--print", "hi"): "claude",
            ("omp", "--continue"): "omp",
        }
        for argv, agent in cases.items():
            with self.subTest(argv=argv):
                self.assertEqual(coding_agent(argv, RULES), agent)

    def test_a_script_runtime_is_looked_past_to_its_script_as_a_snapshot_looks(self) -> None:
        self.assertEqual(coding_agent(("bun", "/home/u/.bun/bin/omp"), RULES), "omp")
        self.assertEqual(coding_agent(("python3", "/home/u/bin/claude", "--print", "hi"), RULES), "claude")
        self.assertIsNone(coding_agent(("bun", "omp"), RULES))
        self.assertIsNone(coding_agent(("bun", "run", "omp"), RULES))
        self.assertIsNone(coding_agent(("node",), RULES))

    def test_a_shell_an_editor_a_viewer_or_any_other_program_is_none(self) -> None:
        for argv in ((), ("",), ("-zsh",), ("/bin/sh",), ("nvim", "omp"), ("less", "claude.log"), ("sleep", "600")):
            with self.subTest(argv=argv):
                self.assertIsNone(coding_agent(argv, RULES))

    def test_with_no_resumable_programs_nothing_is_a_coding_agent(self) -> None:
        self.assertIsNone(coding_agent(("claude",), NO_RESUMABLE_PROGRAMS))

    def test_a_missing_rules_file_says_what_it_means_to_its_reader(self) -> None:
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            load_rules(Path(directory) / "missing.json", stderr, consequence="no agent is listed at rest")
        self.assertIn("no Resumable programs, no agent is listed at rest: cannot use", stderr.getvalue())


class CommandArgvTest(unittest.TestCase):
    def test_a_plain_command_is_split_as_the_shell_splits_it(self) -> None:
        self.assertEqual(command_argv("nvim kitty.conf"), ("nvim", "kitty.conf"))
        self.assertEqual(command_argv("claude --model 'opus 4'"), ("claude", "--model", "opus 4"))
        self.assertEqual(command_argv(r"nvim my\ file"), ("nvim", "my file"))

    def test_more_than_one_plain_command_is_none(self) -> None:
        for cmdline in (
            "git log | less",
            "make && nvim x",
            "nvim $FILE",
            "nvim *.py",
            "nvim ~/x",
            "EDITOR=hx hx x",
            "nvim x > log",
            "nvim 'unclosed",
            "nvim a\nnvim b",
            "",
            "   ",
        ):
            with self.subTest(cmdline=cmdline):
                self.assertIsNone(command_argv(cmdline))


class RulesFileTest(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def load(self, text: str | None) -> tuple[object, str]:
        path = self.directory / "resumable-programs.json"
        if text is not None:
            path.write_text(text)
        stderr = io.StringIO()
        return load_rules(path, stderr), stderr.getvalue()

    def test_a_missing_rules_file_makes_every_window_a_shell_and_says_why_once(self) -> None:
        rules, said = self.load(None)

        self.assertIs(rules, NO_RESUMABLE_PROGRAMS)
        self.assertEqual(said.count("\n"), 1)
        self.assertIn("every window comes back as a shell", said)
        self.assertIn("resumable-programs.json", said)
        self.assertIsNone(resume_command(("nvim", "kitty.conf"), NO_RESUMABLE_PROGRAMS))
        self.assertIsNone(resume_command(("claude",), NO_RESUMABLE_PROGRAMS))
        text = snapshot_text([tab(WindowCapture(1, "/a", ("nvim", "kitty.conf")))], NO_RESUMABLE_PROGRAMS)
        self.assertEqual(launches(text), [[]])

    def test_an_unreadable_rules_file_makes_every_window_a_shell(self) -> None:
        good: dict[str, object] = {"version": 1, "agents": [], "script_runtimes": [], "editors": [], "viewers": []}
        for reason, text in (
            ("not JSON", "{"),
            ("version", json.dumps({**good, "version": 2})),
            ("agents is not a list", json.dumps({**good, "agents": {}})),
            ("not a string", json.dumps({**good, "editors": ["nvim", 1]})),
            ("not a JSON object", "[]"),
        ):
            with self.subTest(reason=reason):
                rules, said = self.load(text)
                self.assertIs(rules, NO_RESUMABLE_PROGRAMS)
                self.assertIn(reason, said)

    def test_the_rules_parse_back_to_what_was_loaded(self) -> None:
        self.assertEqual(parse_rules(RULES_FILE.read_text()), RULES)
        with self.assertRaises(RulesError):
            parse_rules("null")


class WriterTest(unittest.TestCase):
    def test_a_resumable_program_follows_the_launch_options_and_anything_else_is_a_shell(self) -> None:
        text = snapshot_text(
            [
                tab(
                    WindowCapture(1, "/src", ("nvim", "kitty.conf")),
                    WindowCapture(2, "/src", ("sleep", "600")),
                    WindowCapture(3, "/src", ("claude",)),
                    WindowCapture(4, "/src", ("claude", "--print", "hi there")),
                    WindowCapture(5, "/src"),
                )
            ],
            RULES,
        )

        self.assertEqual(
            launches(text),
            [["nvim", "kitty.conf"], [], ["claude", "--continue"], ["claude", "--print", "hi there"], []],
        )
        self.assertIn("launch 'kitty-unserialize-data={\"id\": 1}' --cwd=/src -- nvim kitty.conf", text)

    def test_a_program_word_is_written_as_is_never_expanded(self) -> None:
        text = snapshot_text([tab(WindowCapture(1, "/src", ("nvim", "$HOME's notes", "a\nb")))], RULES)
        # A line break is ANSI-C quoted, which kitty's session parser reads back as `a\nb` (kitty 0.51.1).
        self.assertIn(""" -- nvim '$HOME'"'"'s notes' $'a\\u000ab'\n""", text)

    def test_a_reported_command_wins_a_prompt_is_a_shell_and_only_a_silent_window_reads_its_process(self) -> None:
        reports = WindowReports(cwds={1: "/a", 2: "/b"}, commands={2: "nvim x", 3: "git log | less"})

        def foreground() -> tuple[str, ...]:
            return ("hx",)

        self.assertIsNone(reports.cmdline(1, foreground))
        self.assertEqual(reports.cmdline(2, foreground), ("nvim", "x"))
        self.assertIsNone(reports.cmdline(3, foreground))
        self.assertEqual(reports.cmdline(4, foreground), ("hx",))


class PassTest(unittest.TestCase):
    """A pass writes each window's Resumable program, from its shell's report or else from its process."""

    def setUp(self) -> None:
        state = tempfile.TemporaryDirectory()
        self.addCleanup(state.cleanup)
        self.directory = Path(state.name)

    def snapshot(self, boss: FakeKittyBoss, *, fallback: bool = False) -> str:
        transport = BossTransport(boss)
        reader = LsReader(transport) if fallback else KittyObjectReader(boss)
        keeper = SnapshotKeeper(
            reader, lambda: LsReader(transport), SnapshotFiles(self.directory), FakeMainLoop().arm, rules=RULES
        )
        keeper.tracker.cwd_reported(2, "/b")
        keeper.tracker.command_started(2, "nvim kitty.conf")
        keeper.tracker.cwd_reported(3, "/c")
        keeper.tracker.command_started(3, "sleep 600")
        keeper.tracker.cwd_reported(4, "/d")
        keeper.run_pass()
        return (self.directory / "alpha.kitty-session").read_text()

    def test_reported_commands_and_a_silent_windows_process_are_matched_by_both_readers(self) -> None:
        # Window 1 reported nothing: its foreground process (argv[0] `nvim`) is read from /proc.
        process = subprocess.Popen(["nvim", "-c", "import time; time.sleep(30)"], executable=sys.executable)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        boss = kitty_boss([kitty_tab(1, "alpha", 1, 2, 3, 4)])
        boss.os_window_map[1].tabs[0].windows.groups[0].windows[0].child = FakeChild(pid=process.pid)

        for fallback in (False, True):
            with self.subTest(fallback=fallback):
                self.assertEqual(
                    launches(self.snapshot(boss, fallback=fallback)),
                    [["nvim", "-c", "import time; time.sleep(30)"], ["nvim", "kitty.conf"], [], []],
                )

    def test_a_stopped_command_comes_back_as_a_shell(self) -> None:
        keeper = SnapshotKeeper(
            KittyObjectReader(kitty_boss([kitty_tab(1, "alpha", 1)])),
            lambda: LsReader(BossTransport(kitty_boss())),
            SnapshotFiles(self.directory),
            FakeMainLoop().arm,
            rules=RULES,
        )
        keeper.tracker.cwd_reported(1, "/a")
        keeper.tracker.command_started(1, "hx notes.md")
        keeper.run_pass()
        self.assertEqual(launches((self.directory / "alpha.kitty-session").read_text()), [["hx", "notes.md"]])

        keeper.tracker.command_stopped(1)
        keeper.run_pass()
        self.assertEqual(launches((self.directory / "alpha.kitty-session").read_text()), [[]])


if __name__ == "__main__":
    unittest.main()
