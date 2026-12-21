from collections.abc import Generator
from contextlib import contextmanager

import typer


@contextmanager
def a_failure_ends_the_command(*expected: type[Exception]) -> Generator[None]:
    """Prints an expected failure as `wyndis-ai: <message>` and ends the command with exit code 1; any other
    error keeps its traceback, since it is a bug."""
    try:
        yield
    except expected as error:
        typer.echo(f"wyndis-ai: {error}", err=True)
        raise typer.Exit(1) from None
