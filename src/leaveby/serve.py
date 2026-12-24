"""Local JSON API for the same queries the leave-by CLI runs."""

from __future__ import annotations

import ipaddress
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from leaveby.output import calendar_payload, plan_payload
from leaveby.service import QueryError, execute_arrive_by, execute_calendar

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
LOOPBACK_NAMES = {"localhost"}


class ServeError(Exception):
    """Raised when the local server cannot start."""


def require_loopback_host(host: str) -> str:
    """Return host if it is loopback, otherwise refuse to bind."""
    text = host.strip()
    if not text:
        raise ServeError("Bind address is empty. Use 127.0.0.1.")
    if text.lower() in LOOPBACK_NAMES:
        return text
    try:
        address = ipaddress.ip_address(text)
    except ValueError as exc:
        raise ServeError(
            f"Refusing to bind to {host!r}. Use 127.0.0.1 or localhost."
        ) from exc
    if not address.is_loopback:
        raise ServeError(
            f"Refusing to bind to {host!r}. leave-by serve is localhost only."
        )
    return text


def handle_get(
    path: str,
    query: dict[str, list[str]],
    default_feed: str | None = None,
) -> tuple[int, dict[str, Any]]:
    """Handle one GET request and return an HTTP status plus a JSON object."""
    route = path.rstrip("/") or "/"
    if route == "/":
        return 200, {
            "endpoints": ["/health", "/leave-by", "/calendar"],
            "service": "leave-by",
        }
    if route == "/health":
        return 200, {"ok": True, "service": "leave-by"}
    if route == "/leave-by":
        return _leave_by_response(query, default_feed)
    if route == "/calendar":
        return _calendar_response(query, default_feed)
    return 404, {"error": f"Unknown path {path}."}


def make_handler(default_feed: str | None = None) -> type[BaseHTTPRequestHandler]:
    """Build a request handler that uses one default feed path."""

    class LeaveByHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query, keep_blank_values=True)
            status, payload = handle_get(parsed.path, query, default_feed)
            body = json.dumps(payload, indent=2, sort_keys=True) + "\n"
            encoded = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format: str, *args: object) -> None:
            return

    return LeaveByHandler


def run_server(
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    feed: str | None = None,
) -> None:
    """Bind to a loopback address and serve JSON until interrupted."""
    bind_host = require_loopback_host(host)
    if port < 1 or port > 65535:
        raise ServeError(f"Port {port} is out of range.")
    server = ThreadingHTTPServer((bind_host, port), make_handler(feed))
    bound_host, bound_port = server.server_address[:2]
    print(f"Serving leave-by on http://{bound_host}:{bound_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped leave-by serve.")
    finally:
        server.server_close()


def _leave_by_response(
    query: dict[str, list[str]], default_feed: str | None
) -> tuple[int, dict[str, Any]]:
    try:
        result = execute_arrive_by(
            origin=_first(query, "origin"),
            destination=_first(query, "destination"),
            arrive_by=_first(query, "arrive_by"),
            day=_first(query, "date"),
            feed=_feed_for_request(query, default_feed),
            walk_min=_optional_int(query, "walk_min"),
            dest_walk_min=_optional_int(query, "dest_walk_min") or 0,
            origin_lat=_optional_float(query, "origin_lat"),
            origin_lon=_optional_float(query, "origin_lon"),
        )
    except QueryError as exc:
        return _error_status(exc), {"error": exc.message}
    except ValueError as exc:
        return 400, {"error": str(exc)}
    payload = plan_payload(
        result.plan,
        result.feed,
        result.day,
        origin_query=result.origin_query,
        destination_query=result.destination_query,
        origin_distance_m=result.origin_distance_m,
    )
    return 200, payload


def _calendar_response(
    query: dict[str, list[str]], default_feed: str | None
) -> tuple[int, dict[str, Any]]:
    calendar = _first(query, "calendar")
    if calendar is None:
        return 400, {"error": "Missing calendar."}
    try:
        result = execute_calendar(
            origin=_first(query, "origin"),
            destination=_first(query, "destination"),
            arrive_by=_first(query, "arrive_by"),
            day=_first(query, "date"),
            feed=_feed_for_request(query, default_feed),
            walk_min=_optional_int(query, "walk_min"),
            dest_walk_min=_optional_int(query, "dest_walk_min") or 0,
            origin_lat=_optional_float(query, "origin_lat"),
            origin_lon=_optional_float(query, "origin_lon"),
            calendar=calendar,
            from_station=_first(query, "from"),
            to_station=_first(query, "to"),
            now=_first(query, "now"),
        )
    except QueryError as exc:
        return _error_status(exc), {"error": exc.message}
    except ValueError as exc:
        return 400, {"error": str(exc)}
    payload = calendar_payload(
        result.day,
        result.origin,
        result.destination,
        result.items,
        result.feed,
        origin_query=result.origin_query,
        destination_query=result.destination_query,
        origin_distance_m=result.origin_distance_m,
        walk_min=result.walk_min,
        dest_walk_min=result.dest_walk_min,
    )
    return 200, payload


def _feed_for_request(
    query: dict[str, list[str]], default_feed: str | None
) -> str | None:
    return _first(query, "feed") or default_feed


def _first(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name)
    if not values:
        return None
    text = values[0].strip()
    return text or None


def _optional_int(query: dict[str, list[str]], name: str) -> int | None:
    text = _first(query, name)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise ValueError(f"Invalid {name} {text!r}. Use an integer.") from exc


def _optional_float(query: dict[str, list[str]], name: str) -> float | None:
    text = _first(query, name)
    if text is None:
        return None
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f"Invalid {name} {text!r}. Use a number.") from exc


def _error_status(exc: QueryError) -> int:
    if exc.code == 1:
        return 404
    return 400
