"""
Security-centric helpers shared across the Streamlit app.
"""

from __future__ import annotations

import re
from pathlib import Path

_SAFE_FILENAME_PATTERN = re.compile(r"[^A-Za-z0-9._-]")


def sanitize_filename(original_name: str, prefix: str) -> str:
    """
    Remove path traversal characters and limit the allowable character set.

    Returns a filename that stays within the temp upload directory.
    """
    basename = Path(original_name).name  # Drop any injected directory separators.
    safe_name = _SAFE_FILENAME_PATTERN.sub("_", basename)
    return f"{prefix}_{safe_name}"

