from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.state.changes.write import write_changes


def write_changes_between(
    before: Annotated[Path, typer.Argument(help="Folder of the files as they are")],
    after: Annotated[Path, typer.Argument(help="Folder of the files as they are to be")],
    changes_folder: Annotated[Path, typer.Argument(help="Folder of changes to create, for merge")],
) -> None:
    """Write a folder of changes that turns the files in one folder into those in another, listing only those that
    differ."""
    with a_failure_ends_the_command(OSError):
        write_changes(before, after, changes_folder)
