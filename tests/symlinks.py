"""Shared helper for tests about symbolic links."""

from __future__ import annotations

import os
from pathlib import Path

import pytest


def symlink_or_skip(link: Path, target: Path) -> None:
    """Create a symbolic link; skip when Windows does not grant that privilege."""
    try:
        link.symlink_to(target)
    except OSError as exc:
        if os.name != "nt":
            raise
        pytest.skip(f"symbolic links are not available: {exc}")
