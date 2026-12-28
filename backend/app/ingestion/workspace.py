"""Temporary workspace cleanup."""
from __future__ import annotations

import logging
import os
import shutil
import stat
from pathlib import Path

logger = logging.getLogger(__name__)


def remove_workspace(path: Path | str) -> None:
    """Delete a temporary workspace, including read-only files such as git objects on Windows."""
    root = Path(path)
    if not root.exists():
        return
    for dirpath, _, filenames in os.walk(root):
        for name in filenames:
            target = os.path.join(dirpath, name)
            if not os.path.islink(target):
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
    shutil.rmtree(root, ignore_errors=True)
    if root.exists():
        logger.warning("Temporary workspace could not be fully removed: %s", root)
