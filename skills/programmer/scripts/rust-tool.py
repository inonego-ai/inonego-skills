#!/usr/bin/env python3
"""Compatibility entrypoint for the Inonego Rust convention checker."""
from __future__ import annotations

import sys
from pathlib import Path

# Keep the historical command stable while modularizing the analyzer.
sys.path.insert(0, str(Path(__file__).resolve().parent / "rust-tool"))
from cli import main  # noqa: E402


if __name__ == "__main__":
    sys.exit(main())
