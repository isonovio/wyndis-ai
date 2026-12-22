from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.state.changes.comparison import Difference
from wyndis_ai.state.changes.format import Changes, ChangesError
from wyndis_ai.state.changes.merge import MergeError, merge
from wyndis_ai.state.folder import State


def merge_changes(
    state_root: Annotated[Path, typer.Argument(help="Folder of the state to change")],
    changes_folder: Annotated[Path, typer.Argument(help="Folder of changes: fingerprints.json and files/")],
) -> None:
    """Make every change in a folder of changes to a state, or none when a file changed since they were made."""
    with a_failure_ends_the_command(OSError, ChangesError, MergeError):
        typer.echo(_format_difference(merge(State(state_root), Changes.read(changes_folder))))


def _format_difference(difference: Difference) -> str:
    lines = [
        *(f"replaced {path}" for path in difference.replaced),
        *(f"created {path}" for path in difference.created),
        *(f"deleted {path}" for path in difference.deleted),
    ]
    return "\n".join(lines) or "nothing to change"
