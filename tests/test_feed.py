"""Tests for offline feed resolution order."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from leaveby.feed import cached_feed_path, resolve_feed_path, vendored_fixture_path


def test_explicit_feed_wins_over_env_cache_and_fixture(
    tmp_path: Path,
    fixture_dir: Path,
    fixture_zip: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    explicit = tmp_path / "explicit-feed"
    shutil.copytree(fixture_dir, explicit)
    env_feed = tmp_path / "env-feed"
    shutil.copytree(fixture_dir, env_feed)
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    shutil.copy(fixture_zip, cache_path)
    monkeypatch.setenv("LEAVE_BY_FEED", str(env_feed))

    assert resolve_feed_path(str(explicit)) == explicit


def test_env_var_wins_over_cache_and_fixture(
    tmp_path: Path,
    fixture_dir: Path,
    fixture_zip: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_feed = tmp_path / "env-feed"
    shutil.copytree(fixture_dir, env_feed)
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    shutil.copy(fixture_zip, cache_path)
    monkeypatch.setenv("LEAVE_BY_FEED", str(env_feed))

    assert resolve_feed_path(None) == env_feed


def test_cached_feed_wins_over_vendored_fixture(fixture_zip: Path) -> None:
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    shutil.copy(fixture_zip, cache_path)

    assert resolve_feed_path(None) == cache_path


def test_vendored_fixture_is_the_last_fallback() -> None:
    resolved = resolve_feed_path(None)
    assert resolved == vendored_fixture_path()
    assert (resolved / "stops.txt").is_file()


def test_vendored_fixture_matches_test_snapshot(fixture_dir: Path) -> None:
    packaged = vendored_fixture_path()
    for path in sorted(fixture_dir.iterdir()):
        if path.is_file():
            packaged_text = (packaged / path.name).read_text(encoding="utf-8")
            assert packaged_text == path.read_text(encoding="utf-8")
