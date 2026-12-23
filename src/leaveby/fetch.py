"""Download the public BART GTFS zip into a local file."""

from __future__ import annotations

import os
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from leaveby.gtfs import zip_missing_required_files

BART_GTFS_URL = "https://www.bart.gov/dev/schedules/google_transit.zip"
DOWNLOAD_TIMEOUT_SECONDS = 60
USER_AGENT = "leave-by"


class FetchError(Exception):
    """Raised when the GTFS zip cannot be downloaded or validated."""


def fetch_feed(destination: Path, url: str = BART_GTFS_URL) -> Path:
    """Download a GTFS zip and replace destination only after it validates."""
    destination = destination.expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".part",
        dir=destination.parent,
    )
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        _download(url, tmp_path)
        _validate_download(tmp_path)
        os.replace(tmp_path, destination)
    except FetchError:
        tmp_path.unlink(missing_ok=True)
        raise
    except OSError as exc:
        tmp_path.unlink(missing_ok=True)
        raise FetchError(f"Could not save the BART GTFS feed: {exc}") from exc
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return destination


def _download(url: str, destination: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(
            request, timeout=DOWNLOAD_TIMEOUT_SECONDS
        ) as response:
            with destination.open("wb") as handle:
                shutil.copyfileobj(response, handle)
    except urllib.error.HTTPError as exc:
        raise FetchError(
            f"Could not download the BART GTFS feed: HTTP {exc.code}"
        ) from exc
    except urllib.error.URLError as exc:
        reason = exc.reason if getattr(exc, "reason", None) else exc
        raise FetchError(
            f"Could not download the BART GTFS feed: {reason}"
        ) from exc
    except TimeoutError as exc:
        raise FetchError(
            "Could not download the BART GTFS feed: timed out"
        ) from exc


def _validate_download(path: Path) -> None:
    if not zipfile.is_zipfile(path):
        raise FetchError("Downloaded file is not a valid zip.")
    missing = zip_missing_required_files(path)
    if missing:
        names = ", ".join(missing)
        raise FetchError(
            f"Downloaded zip is missing required GTFS files: {names}."
        )
