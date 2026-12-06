"""Workspace kitten entry point, run inside kitty's process; its logic lives in kitty_workspaces.kitten_app.

  map <keys> kitten /home/andrew/.config/kitty/scripts/workspace_kitten.py <subcommand>

A no-UI kitten (`handle_result.no_ui`): kitty skips `main` and calls
`handle_result` directly, with `args` = [kitten path, *subcommand].

kitty reads this file afresh on every run but keeps each module imported in
its process for its whole life, such as the copies of kitty_workspaces and
kitty_remote the watchers import at startup. So each run takes kitten_app
from the packages as they are on disk: the copy the last run loaded while no
source file has changed since, else a new one. The watchers keep the modules
they started with; a kitty restart picks up changes to them.

Only imports run as kitty loads this file. Loading the packages happens in
`handle_result`, which shows a failure in kitty's error window, since the
which-key path discards the kitten's output.
"""

from __future__ import annotations

import importlib
import os
import sys
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Final, cast

if TYPE_CHECKING:
    from kitty_workspaces.kitten_app import KittenBoss

_PACKAGES: Final = ("kitty_workspaces", "kitty_remote")
"""The packages beside this file that kitten_app is built from."""
_APP: Final = "kitty_workspaces.kitten_app"
_LOADED_FROM: Final = "__workspace_kitten_sources__"
"""The attribute recording, on a kitten_app copy, the sources it was loaded from."""
_LOAD_ERROR_TITLE: Final = "Workspace kitten failed to load"

Sources = frozenset[tuple[str, int, int]]
"""The source files of _PACKAGES, each with its mtime (ns) and size, as Python checks a .pyc against its source."""


def main(args: list[str]) -> None:
    """Required by kitty's kitten loader; never called for a no-UI kitten."""


def handle_result(args: list[str], answer: None, target_window_id: int, boss: KittenBoss) -> None:
    try:
        run = cast("Callable[[Sequence[str], KittenBoss], None]", _current_app().main)
    except Exception:  # whatever the packages raise as they load
        boss.show_error(_LOAD_ERROR_TITLE, traceback.format_exc())
        return
    run(args[1:], boss)


# kitty reads the flag off the function (kittens/runner.py `create_kitten_handler`).
handle_result.__dict__["no_ui"] = True


def _current_app() -> ModuleType:
    """kitten_app as the packages are on disk now."""
    scripts_dir = _scripts_dir()
    sources = _sources(scripts_dir)
    app = sys.modules.get(_APP)
    if app is None or getattr(app, _LOADED_FROM, None) != sources:
        app = _fresh_import(_APP, scripts_dir)
        setattr(app, _LOADED_FROM, sources)
    return app


def _scripts_dir() -> Path:
    """This file's directory: kitty runs it without `__file__`, compiled under its absolute path."""
    return Path(_scripts_dir.__code__.co_filename).parent


def _sources(scripts_dir: Path) -> Sources:
    # Taken before the import reads them, so a file changed meanwhile reloads on the next run.
    return frozenset(
        (entry.path, (stat := entry.stat()).st_mtime_ns, stat.st_size)
        for package in _PACKAGES
        for entry in os.scandir(scripts_dir / package)
        if entry.name.endswith(".py")
    )


def _fresh_import(name: str, scripts_dir: Path) -> ModuleType:
    """Import `name` with every module of _PACKAGES read from disk again; their old copies stay with their holders."""
    for module in [module for module in sys.modules if module.partition(".")[0] in _PACKAGES]:
        del sys.modules[module]
    importlib.invalidate_caches()
    sys.path.insert(0, str(scripts_dir))
    try:
        return importlib.import_module(name)
    finally:
        sys.path.remove(str(scripts_dir))
