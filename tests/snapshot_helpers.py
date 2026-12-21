"""Compare CLI output against golden files under tests/snapshots."""

from __future__ import annotations

import os
import re
from pathlib import Path

SNAPSHOT_DIR = Path(__file__).parent / "snapshots"
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def plain_text(text: str) -> str:
    """Strip ANSI codes and normalize newlines for snapshot compares."""
    cleaned = ANSI_ESCAPE.sub("", text).replace("\r\n", "\n")
    if cleaned and not cleaned.endswith("\n"):
        cleaned += "\n"
    return cleaned


def assert_snapshot(name: str, actual: str) -> None:
    """Compare text to a golden file, or rewrite it when UPDATE_SNAPSHOTS=1."""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SNAPSHOT_DIR / name
    normalized = plain_text(actual)
    if os.environ.get("UPDATE_SNAPSHOTS") == "1":
        path.write_text(normalized, encoding="utf-8")
    expected = path.read_text(encoding="utf-8")
    assert normalized == expected, f"snapshot mismatch: {name}"
