from pathlib import Path

from wyndis_ai.state.folder import Folder, State


def folder_at(path: Path) -> Folder:
    """A folder in a state that starts one level up, for a test that builds a single owner of files."""
    return State(path.parent).folder(path.name)
