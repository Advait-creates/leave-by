"""Resolve which local GTFS snapshot a command should load."""

from __future__ import annotations

import os
from pathlib import Path

FEED_ENV_VAR = "LEAVE_BY_FEED"
CACHE_DIR_NAME = "leave-by"
CACHE_FILE_NAME = "google_transit.zip"


def cache_dir() -> Path:
    """Return the leave-by cache directory, honoring XDG_CACHE_HOME."""
    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache:
        return Path(xdg_cache).expanduser() / CACHE_DIR_NAME
    return Path.home() / ".cache" / CACHE_DIR_NAME


def cached_feed_path() -> Path:
    """Return the default path for a fetched BART GTFS zip."""
    return cache_dir() / CACHE_FILE_NAME


def vendored_fixture_path() -> Path:
    """Return the trimmed GTFS fixture packaged with leave-by."""
    return Path(__file__).resolve().parent / "fixtures" / "gtfs"


def resolve_feed_path(feed: str | None) -> Path:
    """Pick a local feed path. This never downloads anything.

    Order: explicit --feed, then $LEAVE_BY_FEED, then a fetched cache
    zip if it exists, then the vendored fixture.
    """
    if feed:
        return Path(feed).expanduser()
    env_feed = os.environ.get(FEED_ENV_VAR)
    if env_feed:
        return Path(env_feed).expanduser()
    cached = cached_feed_path()
    if cached.is_file():
        return cached
    return vendored_fixture_path()
