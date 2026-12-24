"""Tests for leave-by fetch and offline command lookup."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from leaveby.cli import app, fetch_app, run
from leaveby.feed import cached_feed_path
from leaveby.fetch import BART_GTFS_URL
from snapshot_helpers import plain_text

runner = CliRunner()
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "80"}
WEEKDAY = "2026-12-21"


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._buffer = io.BytesIO(payload)

    def read(self, size: int = -1) -> bytes:
        return self._buffer.read(size)

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _invoke(args: list[str], env: dict[str, str] | None = None) -> Result:
    merged = dict(PLAIN_ENV)
    if env:
        merged.update(env)
    if args and args[0] == "fetch":
        return runner.invoke(fetch_app, args[1:], env=merged)
    return runner.invoke(app, args, env=merged)


def _request_url(request: object) -> str:
    if isinstance(request, urllib.request.Request):
        return request.full_url
    return str(request)


def _serve_bytes(payload: bytes):
    def fake_urlopen(request: object, timeout: float | None = None) -> FakeResponse:
        assert _request_url(request) == BART_GTFS_URL
        return FakeResponse(payload)

    return fake_urlopen


def test_help_lists_fetch() -> None:
    result = _invoke(["--help"])
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "leave-by fetch" in stdout


def test_fetch_help() -> None:
    result = _invoke(["fetch", "--help"])
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "--output" in stdout
    assert "Examples:" in stdout
    assert "leave-by fetch" in stdout
    assert "leave-by fetch --output ./google_transit.zip" in stdout


def test_run_dispatches_fetch(
    fixture_zip: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "urllib.request.urlopen", _serve_bytes(fixture_zip.read_bytes())
    )
    monkeypatch.setattr("sys.argv", ["leave-by", "fetch"])
    with pytest.raises(SystemExit) as exc:
        run()
    captured = capsys.readouterr()
    assert exc.value.code in (0, None)
    assert cached_feed_path().is_file()
    assert "Saved BART GTFS feed to" in captured.out


def test_fetch_saves_zip_to_xdg_cache(
    fixture_zip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "urllib.request.urlopen", _serve_bytes(fixture_zip.read_bytes())
    )
    result = _invoke(["fetch"])
    stdout = plain_text(result.stdout)
    cache_path = cached_feed_path()

    assert result.exit_code == 0
    assert cache_path.is_file()
    assert zipfile.is_zipfile(cache_path)
    assert str(cache_path) in stdout
    assert "Saved BART GTFS feed to" in stdout


def test_fetch_output_flag_writes_custom_path(
    tmp_path: Path, fixture_zip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    destination = tmp_path / "custom" / "bart.zip"
    monkeypatch.setattr(
        "urllib.request.urlopen", _serve_bytes(fixture_zip.read_bytes())
    )
    result = _invoke(["fetch", "--output", str(destination)])

    assert result.exit_code == 0
    assert destination.is_file()
    assert str(destination) in plain_text(result.stdout)
    assert not cached_feed_path().exists()


def test_fetch_network_failure_keeps_existing_cache(
    fixture_zip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    cache_path.write_bytes(fixture_zip.read_bytes())
    original = cache_path.read_bytes()

    def fail_urlopen(request: object, timeout: float | None = None) -> None:
        raise urllib.error.URLError("network is down")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)
    result = _invoke(["fetch"])
    output = plain_text(result.output)

    assert result.exit_code != 0
    assert "Could not download the BART GTFS feed" in output
    assert cache_path.read_bytes() == original


def test_fetch_rejects_invalid_zip_and_keeps_cache(
    fixture_zip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    cache_path.write_bytes(fixture_zip.read_bytes())
    original = cache_path.read_bytes()

    monkeypatch.setattr(
        "urllib.request.urlopen", _serve_bytes(b"this is not a zip")
    )
    result = _invoke(["fetch"])
    output = plain_text(result.output)

    assert result.exit_code != 0
    assert "not a valid zip" in output
    assert cache_path.read_bytes() == original


def test_fetch_rejects_zip_missing_gtfs_files(
    tmp_path: Path, fixture_zip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    cache_path.write_bytes(fixture_zip.read_bytes())
    original = cache_path.read_bytes()

    incomplete = tmp_path / "incomplete.zip"
    with zipfile.ZipFile(incomplete, "w") as archive:
        archive.writestr("stops.txt", "stop_id,stop_name\n")

    monkeypatch.setattr(
        "urllib.request.urlopen", _serve_bytes(incomplete.read_bytes())
    )
    result = _invoke(["fetch"])
    output = plain_text(result.output)

    assert result.exit_code != 0
    assert "missing required GTFS files" in output
    assert cache_path.read_bytes() == original


def test_query_uses_vendored_fixture_without_feed_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_urlopen(request: object, timeout: float | None = None) -> None:
        raise AssertionError("normal commands must not download")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)
    result = _invoke(
        ["DBRK", "RICH", "--arrive-by", "15:20", "--date", WEEKDAY]
    )

    assert result.exit_code == 0
    assert "Leave by 15:03" in plain_text(result.stdout)


def test_query_uses_cached_feed_when_present(
    fixture_zip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    cache_path.write_bytes(fixture_zip.read_bytes())

    def fail_urlopen(request: object, timeout: float | None = None) -> None:
        raise AssertionError("normal commands must not download")

    monkeypatch.setattr("urllib.request.urlopen", fail_urlopen)
    result = _invoke(
        ["DBRK", "RICH", "--arrive-by", "15:20", "--date", WEEKDAY]
    )

    assert result.exit_code == 0
    assert "Leave by 15:03" in plain_text(result.stdout)


def test_explicit_feed_still_wins_in_cli(fixture_dir: Path) -> None:
    cache_path = cached_feed_path()
    cache_path.parent.mkdir(parents=True)
    cache_path.write_bytes(b"not a real feed")

    result = _invoke(
        [
            "DBRK",
            "RICH",
            "--arrive-by",
            "15:20",
            "--date",
            WEEKDAY,
            "--feed",
            str(fixture_dir),
        ]
    )
    assert result.exit_code == 0
    assert "Leave by 15:03" in plain_text(result.stdout)
