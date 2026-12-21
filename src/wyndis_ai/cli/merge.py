from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.state.folder import State
from wyndis_ai.state.merge import Changes, Merged, MergeError, merge


def merge_changes(
    state_root: Annotated[Path, typer.Argument(help="Folder of the state to change")],
    changes_folder: Annotated[Path, typer.Argument(help="Folder of changes: fingerprints.json and files/")],
) -> None:
    """Make every change in a folder of changes to a state, or none when a file changed since they were made."""
    with a_failure_ends_the_command(OSError, MergeError):
        typer.echo(_format_merged(merge(State(state_root), Changes.read(changes_folder))))


def _format_merged(merged: Merged) -> str:
    lines = [
        *(f"replaced {path}" for path in merged.replaced),
        *(f"created {path}" for path in merged.created),
        *(f"deleted {path}" for path in merged.deleted),
    ]
    return "\n".join(lines) or "nothing to change"
