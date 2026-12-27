"""Resumable program matcher: which programs a Workspace snapshot starts again, and with which command line. Pure.

A restored window whose program is a Resumable program starts it again; any
other window comes back as a shell in its directory, so a restart never
re-runs a build, a deletion or a login prompt. The set is ksession's, never a
second list: ksession-rs prints its rules as JSON (`ksession
resumable-programs`), and its build (`make build` in scripts/ksession-rs)
writes them to RULES_FILE beside the kitty config, a generated file never
edited by hand. The Main kitty loads it once (`load_rules`).

A command line's program is its first word, or the script after a script
runtime (`bun /home/u/.bun/bin/omp`), matched by basename:

- a coding agent comes back with its resume flag appended (`claude
  --continue`), unless one of its skip flags is present (`--print`,
  `--resume`, ... in the `--flag` or `--flag=value` form), when it comes
  back unchanged;
- an editor or a viewer (`nvim kitty.conf`, `hx`, `less log.txt`) comes
  back unchanged;
- anything else is a shell.

`resume_command` follows ksession-rs's `resumable::resume_command`; a
differential test (test_resumable_programs_differential) holds the two equal.
A missing or unreadable rules file makes every window a shell; the reason goes
to kitty's stderr once, and the snapshot never fails.

`coding_agent` names the coding agent a command line runs by the same rule,
past a script runtime too: the Agent picker (pickers.agents) lists a window
whose foreground process runs one, and that holds no record, as a coding
agent at rest.

A command line a shell reported through shell integration is the text the
user typed. Only a plain command is matched (`command_argv`): one with a
pipe, a redirection, a list, an expansion, a glob or a leading variable
assignment comes back as a shell, because re-running its words would not run
what the shell ran.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, TextIO, cast

RULES_FILE: Final = Path(__file__).resolve().parents[2] / "resumable-programs.json"
"""The generated rules beside the kitty config this module ships in."""
RULES_VERSION: Final = 1
"""The rules JSON version this matcher reads (ksession-rs `RULES_VERSION`)."""
_PREFIX: Final = "kitty_workspaces.resumable_programs:"
# Characters that make a typed command line more than one plain command: expansions, globs, history,
# comments, operators and line breaks. Rejected wherever they appear, quoted or not: a shell is the safe answer.
_NOT_PLAIN: Final = frozenset("$`*?[]{}~!#;&|<>()\n\r")
_ASSIGNMENT: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


@dataclass(frozen=True, slots=True)
class AgentRule:
    """A coding agent: started again with `resume_flag` unless a skip flag is present."""

    basenames: frozenset[str]
    resume_flag: str
    skip_flags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResumableRules:
    agents: tuple[AgentRule, ...] = ()
    script_runtimes: frozenset[str] = frozenset()
    editors: frozenset[str] = frozenset()
    viewers: frozenset[str] = frozenset()


NO_RESUMABLE_PROGRAMS: Final = ResumableRules()
"""No program is resumable: every window comes back as a shell."""


class RulesError(Exception):
    """The rules file cannot be used: missing, unreadable, of another version, or not of the expected shape."""


def resume_command(argv: Sequence[str], rules: ResumableRules) -> tuple[str, ...] | None:
    """The command a restore starts again for a window running `argv`; None when it comes back as a shell."""
    name = _program_name(argv, rules)
    if name is None:
        return None
    agent = _agent_rule(name, rules)
    if agent is not None:
        if any(arg == flag or arg.startswith(flag + "=") for arg in argv for flag in agent.skip_flags):
            return tuple(argv)
        return (*argv, agent.resume_flag)
    return tuple(argv) if name in rules.editors or name in rules.viewers else None


def coding_agent(argv: Sequence[str], rules: ResumableRules) -> str | None:
    """The coding agent `argv` runs, its program's basename (past a script runtime: `bun /home/u/.bun/bin/omp` runs
    `omp`); None for any other program."""
    name = _program_name(argv, rules)
    return name if name is not None and _agent_rule(name, rules) is not None else None


def command_argv(cmdline: str) -> tuple[str, ...] | None:
    """The words of a command line a shell reported, if it is one plain command; else None."""
    if not _NOT_PLAIN.isdisjoint(cmdline):
        return None
    try:
        words = shlex.split(cmdline)
    except ValueError:
        return None
    if not words or _ASSIGNMENT.match(words[0]):
        return None
    return tuple(words)


def parse_rules(text: str) -> ResumableRules:
    """The rules in `text`, the JSON `ksession resumable-programs` prints; RulesError when they cannot be used."""
    try:
        document: object = json.loads(text)
    except ValueError as error:
        raise RulesError(f"not JSON: {error}") from error
    fields = _fields(document, "the rules")
    version = fields.get("version")
    if version != RULES_VERSION:
        raise RulesError(f"version {version!r}, this matcher reads version {RULES_VERSION}")
    return ResumableRules(
        agents=tuple(_agent(entry) for entry in _list(fields.get("agents"), "agents")),
        script_runtimes=frozenset(_strings(fields.get("script_runtimes"), "script_runtimes")),
        editors=frozenset(_strings(fields.get("editors"), "editors")),
        viewers=frozenset(_strings(fields.get("viewers"), "viewers")),
    )


def load_rules(
    path: Path = RULES_FILE, stderr: TextIO | None = None, *, consequence: str = "every window comes back as a shell"
) -> ResumableRules:
    """The rules at `path`; with a missing or unreadable file, no Resumable programs and the reason on `stderr`, with
    what that means to the reader, its `consequence`."""
    try:
        return parse_rules(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, RulesError) as error:
        print(
            f"{_PREFIX} no Resumable programs, {consequence}: cannot use {path}: {error}",
            file=sys.stderr if stderr is None else stderr,
        )
        return NO_RESUMABLE_PROGRAMS


def _program_name(argv: Sequence[str], rules: ResumableRules) -> str | None:
    """The basename of the program `argv` runs, looking past a script runtime to its script path."""
    if not argv:
        return None
    first = _basename(argv[0])
    if first in rules.script_runtimes:
        return _basename(argv[1]) if len(argv) > 1 and "/" in argv[1] else None
    return first


def _agent_rule(name: str, rules: ResumableRules) -> AgentRule | None:
    """The coding agent whose basenames hold program `name`; None when it is none."""
    return next((rule for rule in rules.agents if name in rule.basenames), None)


def _basename(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _agent(entry: object) -> AgentRule:
    fields = _fields(entry, "an agent")
    resume_flag = fields.get("resume_flag")
    if not isinstance(resume_flag, str):
        raise RulesError("an agent's resume_flag is not a string")
    return AgentRule(
        basenames=frozenset(_strings(fields.get("basenames"), "basenames")),
        resume_flag=resume_flag,
        skip_flags=_strings(fields.get("skip_flags"), "skip_flags"),
    )


def _fields(value: object, what: str) -> Mapping[object, object]:
    if not isinstance(value, dict):
        raise RulesError(f"{what} is not a JSON object")
    return cast("Mapping[object, object]", value)


def _list(value: object, what: str) -> Sequence[object]:
    if not isinstance(value, list):
        raise RulesError(f"{what} is not a list")
    return cast("Sequence[object]", value)


def _strings(value: object, what: str) -> tuple[str, ...]:
    items = _list(value, what)
    strings = tuple(item for item in items if isinstance(item, str))
    if len(strings) != len(items):
        raise RulesError(f"{what} holds a value that is not a string")
    return strings
