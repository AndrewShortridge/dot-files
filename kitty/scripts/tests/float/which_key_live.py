"""Live which-key test support: this checkout's ctrl+space map and which-key kitten, in a private kitty.

Shared by the float suite's live tests and the Workspace suite's (scripts/tests/workspaces/run.sh puts this
directory on PYTHONPATH). Not a test module: unittest discover collects only test_*.py.
"""

from __future__ import annotations

import shutil
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Final
from unittest import mock

from kitty_remote import live_testing
from kitty_remote.live_testing import REPO, WHICH_KEY, KittyInstance, real_conf_line

LIVE_CONFIG: Final = str(Path.home() / ".config" / "kitty")
"""Where kitty.conf's and the Chord spec's script paths point, the home directory expanded: the live config, which
this checkout need not be."""
SPEC_LIVE_CONFIG: Final = "{_HOME}/.config/kitty"
"""LIVE_CONFIG as the Chord spec's source writes it: inside f-strings, the home directory as its `_HOME`."""


def checkout_conf_line(option: str) -> str:
    """real_conf_line with its paths into the live config pointing into this checkout, so a worktree tests its own code."""
    return real_conf_line(option).replace(f"{LIVE_CONFIG}/", f"{REPO}/")


@contextmanager
def checkout_ctrl_space() -> Generator[None]:
    """While entered, live_testing.open_which_key runs this checkout's ctrl+space map, not the live config's."""
    with mock.patch.object(live_testing, "real_conf_line", checkout_conf_line):
        yield


def which_key_copy(kitty: KittyInstance) -> Path:
    """A copy of this checkout's which-key kitten in the instance's config dir; its which_key.py.

    kitty 0.51.1 cannot start a kitten whose path is about 89 characters or longer ("Out of buffer space calling
    sprintf"), which a worktree's kittens/which_key.py is; the copy's path is short.
    """
    root = kitty.config_dir / "which-key"
    kittens = root / "kittens"
    shutil.copytree(WHICH_KEY.parent, kittens, ignore=shutil.ignore_patterns("__pycache__"))
    # The kitten imports the Workspace model and the float protocol from <its dir>/../scripts.
    (root / "scripts").symlink_to(REPO / "scripts")
    return kittens / WHICH_KEY.name


def which_key_with_chord(kitty: KittyInstance, key: str, action: str) -> Path:
    """which_key_copy, its spec ending in one more top-level chord; its which_key.py."""
    which_key = which_key_copy(kitty)
    chord = {"key": key, "action": action, "desc": action}
    with (which_key.parent / "which_key_spec.py").open("a") as spec:
        spec.write(f"\nSPEC.append({chord!r})\n")
    return which_key


def which_key_from_checkout(kitty: KittyInstance) -> Path:
    """which_key_copy, its Chord spec's paths into the live config pointing into the copy, whose scripts/ is this
    checkout's: a chord runs this checkout's script, by a short path. Its which_key.py."""
    which_key = which_key_copy(kitty)
    spec = which_key.parent / "which_key_spec.py"
    spec.write_text(spec.read_text().replace(f"{SPEC_LIVE_CONFIG}/", f"{which_key.parents[1]}/"))
    return which_key
