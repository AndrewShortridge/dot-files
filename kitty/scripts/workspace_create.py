#!/usr/bin/env python3
"""Create overlay entry point, the program `g c` launches as a kitty overlay; logic lives in kitty_workspaces.

Python puts this script's own directory first on sys.path, which is where
kitty_workspaces lives.
"""

import sys

from kitty_workspaces.create_app import main

if __name__ == "__main__":
    sys.exit(main())
