"""Shared fixtures for GTFS parser tests."""

import zipfile
from pathlib import Path

import pytest

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "gtfs"


@pytest.fixture(autouse=True)
def isolate_feed_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep tests off the real user cache and any local LEAVE_BY_FEED."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    monkeypatch.delenv("LEAVE_BY_FEED", raising=False)


@pytest.fixture
def fixture_dir() -> Path:
    return FIXTURE_DIR


@pytest.fixture
def fixture_zip(tmp_path: Path) -> Path:
    zip_path = tmp_path / "bart-fixture.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        for path in sorted(FIXTURE_DIR.iterdir()):
            if path.is_file():
                archive.write(path, arcname=path.name)
    return zip_path
