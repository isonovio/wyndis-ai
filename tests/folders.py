from pathlib import Path

from wyndis_ai.state.folder import Folder, State


def folder_at(folder: Path) -> Folder:
    """A folder in a state that starts one level up, for a test that builds a single owner of files."""
    return State(folder.parent).folder(folder.name)
