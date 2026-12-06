#!/usr/bin/env python3
"""Sidebar entry point, the program of the Sidebar dock (workspace_kitten.py sidebar-toggle); logic lives in kitty_workspaces.

Python puts this script's own directory first on sys.path, which is where
kitty_workspaces lives.
"""

import sys

from kitty_workspaces.sidebar_app import main

if __name__ == "__main__":
    sys.exit(main())
