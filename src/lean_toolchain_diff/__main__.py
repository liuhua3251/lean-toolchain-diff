"""Module entry point for `python -m lean_toolchain_diff`."""

from __future__ import annotations

import sys

from lean_toolchain_diff.cli import main

if __name__ == "__main__":
    sys.exit(main())
