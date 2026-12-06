#!/usr/bin/env python3
# Unit tests for the which-key dispatch (kittens/which_key.py): the detached sh
# scripts that run a chosen chord's action and report its failures.
#
# No real kitty: each script runs under sh against a stub `kitty` that records
# its `@` commands, fails the ones a test asks it to, and "opens" the failure
# window by running that window's program with its output captured. Each test
# owns a temp dir, so the user's ~/.cache/which_key is never touched.
import importlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

# repo root on sys.path so `kittens.which_key` imports.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", ".."))

# Importing which_key builds the trie through its disk cache, and puts kittens/
# and scripts/ on sys.path to import its siblings as top-level modules. Keep the
# cache out of the user's ~/.cache, and the path and those modules out of the
# other suites sharing this process (they import the siblings as kittens.*).
with (
    tempfile.TemporaryDirectory() as _cache,
    mock.patch.dict(os.environ, {"XDG_CACHE_HOME": _cache}),
    mock.patch.dict(sys.modules),
    mock.patch.object(sys, "path", list(sys.path)),
):
    wk = importlib.import_module("kittens.which_key")


# The stub kitty: every `@` command goes to $STUB_CALLS (one argument per line,
# then a `--` line); a command named in $STUB_FAIL prints an error and exits 1;
# `launch` runs the window's program (the words after `--title <title>`) with
# no input, its screen going to $STUB_WINDOW.
STUB_KITTY = r"""#!/bin/sh
printf '%s\n' "$@" -- >>"$STUB_CALLS"
case " $STUB_FAIL " in *" $2 "*) echo "Error: $2 went wrong" >&2; exit 1;; esac
if [ "$2" = launch ]; then
  shift 5
  "$@" </dev/null >"$STUB_WINDOW"
fi
"""

TIMESTAMP = r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d"


class DispatchScriptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.kitty = os.path.join(self.dir, "kitty")
        with open(self.kitty, "w") as fh:
            fh.write(STUB_KITTY)
        os.chmod(self.kitty, 0o755)
        self.calls_file = os.path.join(self.dir, "calls")
        self.window_file = os.path.join(self.dir, "window")
        # A log dir that does not exist yet: the report creates it.
        self.log = os.path.join(self.dir, "cache", "which_key", "dispatch.log")

    def run_script(self, script, fail=""):
        env = dict(os.environ, STUB_CALLS=self.calls_file, STUB_WINDOW=self.window_file, STUB_FAIL=fail)
        # The exit status is nobody's: the script runs detached.
        subprocess.run(["sh", "-c", script], env=env, timeout=5)

    def calls(self):
        """The stub's commands, each as its argument list."""
        if not os.path.exists(self.calls_file):
            return []
        with open(self.calls_file) as fh:
            words = fh.read().split("\n")[:-1]
        commands, current = [], []
        for word in words:
            if word == "--":
                commands.append(current)
                current = []
            else:
                current.append(word)
        return commands

    def read(self, path):
        with open(path) as fh:
            return fh.read()

    def dispatch(self, action, fail=""):
        self.run_script(wk.dispatch_script(self.kitty, 7, action, self.log), fail)

    def test_success_focuses_the_parent_then_runs_the_action_word_by_word_and_reports_nothing(self):
        self.dispatch("kitten /cfg/scripts/workspace_kitten.py save-recipe")

        self.assertEqual(
            self.calls(),
            [
                ["@", "focus-window", "--match", "id:7"],
                ["@", "action", "kitten", "/cfg/scripts/workspace_kitten.py", "save-recipe"],
            ],
        )
        self.assertFalse(os.path.exists(self.log))

    def test_a_failing_action_is_logged_with_a_timestamp_and_shown_in_a_kitty_window(self):
        self.dispatch("kitten /cfg/broken.py", fail="action")

        logged = self.read(self.log)
        self.assertRegex(
            logged,
            f"^{TIMESTAMP} which-key: `kitten /cfg/broken.py` failed:\nError: action went wrong\n$",
        )
        launch = self.calls()[-1]
        self.assertEqual(launch[:5], ["@", "launch", "--type=overlay", "--title", wk.FAILURE_TITLE])
        window = self.read(self.window_file)
        self.assertIn(logged.rstrip("\n"), window)
        self.assertIn(self.log, window)

    def test_a_failing_focus_skips_the_action_and_reports(self):
        self.dispatch("close_window", fail="focus-window")

        self.assertNotIn("action", [call[1] for call in self.calls()])
        self.assertIn("`close_window` failed:\nError: focus-window went wrong", self.read(self.log))

    def test_each_failure_appends_to_the_log(self):
        self.dispatch("close_window", fail="action")
        self.dispatch("close_tab", fail="action")

        self.assertEqual(
            re.findall(f"^{TIMESTAMP} which-key: `(\\w+)` failed:$", self.read(self.log), re.M),
            ["close_window", "close_tab"],
        )

    def test_a_failing_failure_window_still_lands_in_the_log(self):
        self.dispatch("close_window", fail="action launch")

        logged = self.read(self.log)
        self.assertIn("Error: action went wrong", logged)
        self.assertIn("Error: launch went wrong", logged)

    def test_a_parent_lookup_failure_is_reported_and_runs_nothing(self):
        script = wk.lookup_failure_script(self.kitty, "close_window", "Error: No matching windows", self.log)

        self.run_script(script)

        self.assertEqual([call[1] for call in self.calls()], ["launch"])
        self.assertRegex(
            self.read(self.log),
            f"^{TIMESTAMP} which-key: found no window under the popup to run `close_window` on:\n"
            "Error: No matching windows\n$",
        )
        self.assertIn("Error: No matching windows", self.read(self.window_file))


class RunDetachedTest(unittest.TestCase):
    def test_the_detached_script_holds_no_handle_on_the_callers_terminal(self):
        # kitty keeps the which-key overlay open while any process holds its
        # pty; the dispatch must not (or a saved recipe holds the overlay).
        # $$ is the detached sh itself, even inside $(...).
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "fds")
            wk._run_detached(f'fds=$(readlink /proc/$$/fd/0 /proc/$$/fd/1 /proc/$$/fd/2); echo "$fds" >{out}').wait(5)
            with open(out) as fh:
                self.assertEqual(fh.read().split(), ["/dev/null"] * 3)


class DispatchLogPathTest(unittest.TestCase):
    def test_the_log_lives_in_the_xdg_cache_dir(self):
        with mock.patch.dict(os.environ, {"XDG_CACHE_HOME": "/xdg/cache"}):
            self.assertEqual(wk.dispatch_log_path(), "/xdg/cache/which_key/dispatch.log")

    def test_without_xdg_cache_home_the_log_lives_in_dot_cache(self):
        with mock.patch.dict(os.environ, {"HOME": "/home/u"}):
            os.environ.pop("XDG_CACHE_HOME", None)
            self.assertEqual(wk.dispatch_log_path(), "/home/u/.cache/which_key/dispatch.log")


if __name__ == "__main__":
    unittest.main()
