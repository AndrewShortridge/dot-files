"""How the no-UI kittens beside this file run inside kitty: kitty's calling convention, and their code as it is on disk.

  from kitten_loading import main as main, no_ui

A no-UI kitten (`no_ui`) runs in kitty's own process: kitty skips its `main`
(which its loader still requires; import this one) and calls `handle_result`
with `args` = [kitten path, *arguments]. kitty runs the kitten file afresh on
every run, with the file's directory on sys.path while the file executes, but
keeps every module imported in its process for its whole life. So
`current_app` takes the kitten's app module from the code as it is on disk: the
copy the last run loaded while no source file has changed since, else a new
one. Whoever holds an old copy (a watcher started with kitty, a floating window
still open) keeps it. This module itself is kept for kitty's whole life: a
change to it takes effect after a kitty restart.

A failure to load shows in kitty's error window, since a key map discards the
kitten's output.
"""

from __future__ import annotations

import importlib
import os
import sys
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Final, Protocol, TypeVar

_SCRIPTS_DIR: Final = Path(__file__).resolve().parent
"""Where the kittens and the code they load live."""
_LOADED_FROM: Final = "__kitten_sources__"
"""The attribute recording, on an app module copy, the sources it was loaded from."""

Sources = frozenset[tuple[str, int, int]]
"""Source files, each with its mtime (ns) and size, as Python checks a .pyc against its source."""

_HandleResult = TypeVar("_HandleResult", bound=Callable[..., None])


class ErrorWindow(Protocol):
    """The part of kitty's Boss that reports a failure."""

    def show_error(self, title: str, msg: str) -> None: ...


def main(args: list[str]) -> None:
    """Required by kitty's kitten loader; never called for a no-UI kitten."""


def no_ui(handle_result: _HandleResult) -> _HandleResult:
    """Mark `handle_result` as a no-UI kitten's; kitty reads the flag off it (kittens/runner.py `create_kitten_handler`)."""
    handle_result.__dict__["no_ui"] = True
    return handle_result


def current_app(app: str, code: Sequence[str], boss: ErrorWindow, failure_title: str) -> ModuleType | None:
    """Module `app` as `code` (top-level packages and modules beside this file) is on disk now.

    None once kitty's error window, titled `failure_title`, shows why it failed to load.
    """
    try:
        return _current(app, code)
    except Exception:  # whatever the code raises as it loads
        boss.show_error(failure_title, traceback.format_exc())
        return None


def _current(app: str, code: Sequence[str]) -> ModuleType:
    sources = _sources(code)
    module = sys.modules.get(app)
    if module is None or getattr(module, _LOADED_FROM, None) != sources:
        module = _fresh_import(app, code)
        setattr(module, _LOADED_FROM, sources)
    return module


def _sources(code: Sequence[str]) -> Sources:
    # Taken before the import reads them, so a file changed meanwhile reloads on the next run.
    return frozenset((path, (stat := os.stat(path)).st_mtime_ns, stat.st_size) for path in _source_paths(code))


def _source_paths(code: Sequence[str]) -> list[str]:
    paths: list[str] = []
    for name in code:
        package = _SCRIPTS_DIR / name
        if package.is_dir():
            paths.extend(entry.path for entry in os.scandir(package) if entry.name.endswith(".py"))
        else:
            paths.append(str(package.with_name(f"{name}.py")))
    return paths


def _fresh_import(app: str, code: Sequence[str]) -> ModuleType:
    """Import `app` with every module of `code` read from disk again; their old copies stay with their holders."""
    for module in [module for module in sys.modules if module.partition(".")[0] in code]:
        del sys.modules[module]
    importlib.invalidate_caches()
    sys.path.insert(0, str(_SCRIPTS_DIR))
    try:
        return importlib.import_module(app)
    finally:
        sys.path.remove(str(_SCRIPTS_DIR))
