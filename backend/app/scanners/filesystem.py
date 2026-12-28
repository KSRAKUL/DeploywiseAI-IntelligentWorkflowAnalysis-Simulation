"""Shared workspace traversal for the native scanners."""
from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

IGNORE_DIRS = {
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "venv",
    "dist",
    "build",
}


def iter_files(root: Path) -> Iterator[Path]:
    """Yield regular files in a stable order, skipping links and generated directories."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if not path.is_symlink():
                yield path
