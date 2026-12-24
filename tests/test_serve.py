"""Tests for the localhost JSON API."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from leaveby.cli import run, serve_app
from leaveby.output import ARRIVE_BY_JSON_FIELDS, CALENDAR_JSON_FIELDS
from leaveby.serve import (
    ServeError,
    handle_get,
    make_handler,
    require_loopback_host,
)
from snapshot_helpers import plain_text

runner = CliRunner()
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb", "COLUMNS": "80"}
WEEKDAY = "2026-12-21"
FEED = str(Path(__file__).parent / "fixtures" / "gtfs")
CALENDAR = str(Path(__file__).parent / "fixtures" / "classes.ics")


def _invoke(args: list[str]) -> Result:
    return runner.invoke(serve_app, args, env=dict(PLAIN_ENV))


def test_serve_help() -> None:
    result = _invoke(["--help"])
    stdout = plain_text(result.stdout)
    assert result.exit_code == 0
    assert "--host" in stdout
    assert "--port" in stdout
    assert "--feed" in stdout
    assert "Examples:" in stdout
    assert "leave-by serve" in stdout
    assert "curl http://127.0.0.1:8000/health" in stdout


def test_loopback_hosts_are_allowed() -> None:
    assert require_loopback_host("127.0.0.1") == "127.0.0.1"
    assert require_loopback_host("localhost") == "localhost"
    assert require_loopback_host("::1") == "::1"


def test_non_loopback_hosts_are_refused() -> None:
    for host in ("0.0.0.0", "8.8.8.8", "example.com", ""):
        with pytest.raises(ServeError):
            require_loopback_host(host)


def test_serve_cli_refuses_non_loopback_bind() -> None:
    result = _invoke(["--host", "0.0.0.0"])
    output = plain_text(result.output)
    assert result.exit_code != 0
    assert "localhost only" in output


def test_run_dispatches_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, object] = {}

    def fake_run_server(
        host: str = "127.0.0.1",
        port: int = 8000,
        feed: str | None = None,
    ) -> None:
        seen["host"] = host
        seen["port"] = port
        seen["feed"] = feed

    monkeypatch.setattr("leaveby.cli.run_server", fake_run_server)
    monkeypatch.setattr(
        "sys.argv",
        ["leave-by", "serve", "--port", "8765", "--feed", FEED],
    )
    with pytest.raises(SystemExit) as exc:
        run()
    assert exc.value.code in (0, None)
    assert seen == {"host": "127.0.0.1", "port": 8765, "feed": FEED}


def test_handle_get_health_and_unknown_path() -> None:
    status, payload = handle_get("/health", {})
    assert status == 200
    assert payload["ok"] is True

    status, payload = handle_get("/nope", {})
    assert status == 404
    assert "Unknown path" in payload["error"]


def test_handle_get_leave_by_matches_cli_json() -> None:
    status, payload = handle_get(
        "/leave-by",
        {
            "origin": ["DBRK"],
            "destination": ["RICH"],
            "arrive_by": ["15:20"],
            "date": [WEEKDAY],
            "feed": [FEED],
        },
    )
    assert status == 200
    assert tuple(sorted(payload)) == tuple(sorted(ARRIVE_BY_JSON_FIELDS))
    assert payload["leave_by"] == "15:03:00"
    assert payload["backup"]["minutes_late"] == 5


def test_handle_get_coordinate_origin() -> None:
    status, payload = handle_get(
        "/leave-by",
        {
            "origin": ["37.8715,-122.2681"],
            "destination": ["RICH"],
            "arrive_by": ["15:20"],
            "date": [WEEKDAY],
            "feed": [FEED],
        },
    )
    assert status == 200
    assert payload["origin"]["stop_id"] == "DBRK"
    assert payload["walk_min"] == 2


def test_handle_get_calendar() -> None:
    status, payload = handle_get(
        "/calendar",
        {
            "calendar": [CALENDAR],
            "from": ["RICH"],
            "to": ["DBRK"],
            "date": [WEEKDAY],
            "now": ["14:00"],
            "feed": [FEED],
        },
    )
    assert status == 200
    assert tuple(sorted(payload)) == tuple(sorted(CALENDAR_JSON_FIELDS))
    summaries = [event["summary"] for event in payload["events"]]
    assert "CS 61A Lecture" in summaries
    lecture = next(
        event
        for event in payload["events"]
        if event["summary"] == "CS 61A Lecture"
    )
    assert lecture["leave_by"] == "14:51:00"


def test_handle_get_missing_itinerary_is_not_found() -> None:
    status, payload = handle_get(
        "/leave-by",
        {
            "origin": ["EMBR"],
            "destination": ["RICH"],
            "arrive_by": ["14:00"],
            "date": [WEEKDAY],
            "feed": [FEED],
        },
    )
    assert status == 404
    assert "No itinerary" in payload["error"]


def test_handle_get_bad_query_is_a_client_error() -> None:
    status, payload = handle_get(
        "/leave-by",
        {
            "origin": ["DBRK"],
            "destination": ["RICH"],
            "date": [WEEKDAY],
            "feed": [FEED],
        },
    )
    assert status == 400
    assert "Missing --arrive-by" in payload["error"]


def test_localhost_server_returns_leave_by_json() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(FEED))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        url = (
            f"http://{host}:{port}/leave-by"
            f"?origin=DBRK&destination=RICH&arrive_by=15:20&date={WEEKDAY}"
        )
        with urllib.request.urlopen(url, timeout=5) as response:
            assert response.status == 200
            payload = json.loads(response.read().decode("utf-8"))
        assert payload["leave_by"] == "15:03:00"
        assert payload["destination"]["stop_id"] == "RICH"

        health = f"http://{host}:{port}/health"
        with urllib.request.urlopen(health, timeout=5) as response:
            health_payload = json.loads(response.read().decode("utf-8"))
        assert health_payload["ok"] is True
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_localhost_server_returns_json_errors() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(FEED))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address[:2]
        url = f"http://{host}:{port}/leave-by?origin=NOPE&destination=RICH&arrive_by=15:20&date={WEEKDAY}"
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(url, timeout=5)
        assert exc.value.code == 400
        payload = json.loads(exc.value.read().decode("utf-8"))
        assert "No stop matching" in payload["error"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
