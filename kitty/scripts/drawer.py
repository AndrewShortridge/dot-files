#!/usr/bin/env python3
"""Drawer launcher entry point (which-key ctrl+space>d, COSMIC Super+grave); logic lives in kitty_drawer.

Python puts this script's own directory first on sys.path, which is where
kitty_drawer lives.
"""

import sys

from kitty_drawer.cli import main

if __name__ == "__main__":
    sys.exit(main())
