"""Command-line entry point for leave-by."""

import typer

from leaveby import __version__

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Find the latest BART departure that still gets you there on time.",
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Find the latest BART departure that still gets you there on time."""
