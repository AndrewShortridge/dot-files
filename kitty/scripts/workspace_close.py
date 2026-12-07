#!/usr/bin/env python3
"""Close prompt entry point, the overlay `g x` opens on an Ad-hoc Workspace; logic lives in kitty_workspaces.

Python puts this script's own directory first on sys.path, which is where
kitty_workspaces lives.
"""

import sys

from kitty_workspaces.close_app import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
