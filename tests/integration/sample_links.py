"""Shared helper to build a variant of the official sample without duplicating it."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def link_or_copy(link: Path, target: Path) -> None:
    """Give ``link`` the content of ``target``: a symbolic link, or a copy where Windows forbids links."""
    try:
        link.symlink_to(target)
    except OSError:
        if os.name != "nt":
            raise
        shutil.copyfile(target, link)
