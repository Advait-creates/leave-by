"""CLI smoke tests for --help and --version."""

import re

from typer.testing import CliRunner

from leaveby import __version__
from leaveby.cli import app

runner = CliRunner()
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
PLAIN_ENV = {"NO_COLOR": "1", "TERM": "dumb"}


def _plain(text: str) -> str:
    return ANSI_ESCAPE.sub("", text)


def test_help() -> None:
    result = runner.invoke(app, ["--help"], env=PLAIN_ENV)
    stdout = _plain(result.stdout)
    assert result.exit_code == 0
    assert "Usage" in stdout
    assert "--version" in stdout


def test_version() -> None:
    result = runner.invoke(app, ["--version"], env=PLAIN_ENV)
    stdout = _plain(result.stdout)
    assert result.exit_code == 0
    assert __version__ in stdout
