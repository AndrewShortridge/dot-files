"""Live-test support for the suites that open a Drawer over a private kitty (the Workspace and Picker live tests)."""

from __future__ import annotations

from collections.abc import Generator, Sequence
from contextlib import contextmanager
from typing import TypeVar

from kitty_remote.fake_kitty import unused_address
from kitty_remote.live_testing import KittyInstance, binary

_Kitty = TypeVar("_Kitty", bound=KittyInstance)


@contextmanager
def private_drawer(
    host: KittyInstance, kind: type[_Kitty], group: str, overrides: Sequence[str] = ()
) -> Generator[_Kitty]:
    """A Drawer (`kitten quick-access-terminal`) drawn with `host`'s kitty.conf, as a `kind`; ended on exit, whatever
    happens.

    It runs in its own instance group `group` (unique per test run), so it never shows or hides your own Drawer;
    `overrides` are quick-access-terminal options as `name=value`.
    """
    address = unused_address()
    argv = [binary("kitten"), "quick-access-terminal", "--override", f"kitty_conf={host.config_dir / 'kitty.conf'}"]
    for override in overrides:
        argv += ["--override", override]
    argv += ["--instance-group", group, "--listen-on", address]
    with kind.running(argv, address, host.config_dir, "drawer.log") as drawer:
        yield drawer
