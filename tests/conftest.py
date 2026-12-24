"""Shared fixtures for GTFS parser tests."""

import urllib.request
import zipfile
from pathlib import Path
from urllib.parse import urlparse

import pytest

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "gtfs"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@pytest.fixture(autouse=True)
def isolate_feed_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Keep tests off the real user cache and any local LEAVE_BY_FEED."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    monkeypatch.delenv("LEAVE_BY_FEED", raising=False)


@pytest.fixture(autouse=True)
def block_public_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that tries to download from the public internet."""
    real_urlopen = urllib.request.urlopen

    def guarded(request: object, *args: object, **kwargs: object):
        url = (
            request.full_url
            if isinstance(request, urllib.request.Request)
            else str(request)
        )
        host = urlparse(url).hostname
        if host in LOOPBACK_HOSTS:
            return real_urlopen(request, *args, **kwargs)
        raise AssertionError(f"tests must not call the public internet: {url}")

    monkeypatch.setattr("urllib.request.urlopen", guarded)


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
