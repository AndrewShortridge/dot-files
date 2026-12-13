"""Workspace recipe files: which Workspaces have a Workspace recipe, read off the recipes directory.

Inside kitty the recipes directory is RECIPES_DIR in kitty's config dir. The
Sidebar runs outside kitty, as kitty's child with kitty's environment, so it
finds the same config dir the way kitty does (`kitty_config_dir`).
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Mapping
from pathlib import Path

from kitty_workspaces.adapter import RECIPE_SUFFIX, RECIPES_DIR


def recipe_names(recipes_dir: Path) -> frozenset[str]:
    """The Workspace names with a recipe in `recipes_dir`; none when it does not exist. OSError when unreadable."""
    try:
        entries = os.scandir(recipes_dir)
    except FileNotFoundError:
        return frozenset()
    with entries:
        return frozenset(
            entry.name.removesuffix(RECIPE_SUFFIX)
            for entry in entries
            if len(entry.name) > len(RECIPE_SUFFIX) and entry.name.endswith(RECIPE_SUFFIX) and entry.is_file()
        )


def kitty_recipes_dir() -> Path:
    """The Workspace recipes directory of the kitty this runs in: RECIPES_DIR in its config dir. Only in kitty's process."""
    config_dir: object = importlib.import_module("kitty.constants").config_dir
    if not isinstance(config_dir, str):
        raise TypeError(f"kitty.constants.config_dir is {config_dir!r}, not a path")
    return Path(config_dir) / RECIPES_DIR


def kitty_config_dir(environ: Mapping[str, str]) -> Path:
    """The config dir a kitty started with `environ` uses, found as kitty finds it (kitty.constants.config_dir).

    $KITTY_CONFIG_DIRECTORY when set; else the first `kitty` directory holding
    a kitty.conf under $XDG_CONFIG_HOME, ~/.config, then each of
    $XDG_CONFIG_DIRS; else `kitty` under $XDG_CONFIG_HOME or ~/.config.
    """
    explicit = environ.get("KITTY_CONFIG_DIRECTORY")
    if explicit is not None:
        return _absolute(explicit)
    locations: list[Path] = []
    if "XDG_CONFIG_HOME" in environ:
        locations.append(_absolute(environ["XDG_CONFIG_HOME"]))
    locations.append(_absolute("~/.config"))
    locations.extend(
        _absolute(location) for location in environ.get("XDG_CONFIG_DIRS", "").split(os.pathsep) if location
    )
    for location in locations:
        candidate = location / "kitty"
        if os.access(candidate, os.W_OK) and (candidate / "kitty.conf").exists():
            return candidate
    return _absolute(environ.get("XDG_CONFIG_HOME") or "~/.config") / "kitty"


def sidebar_recipes_dir(environ: Mapping[str, str]) -> Path:
    """The Workspace recipes directory of the kitty whose child has `environ`."""
    return kitty_config_dir(environ) / RECIPES_DIR


def _absolute(path: str) -> Path:
    return Path(os.path.abspath(os.path.expanduser(path)))
