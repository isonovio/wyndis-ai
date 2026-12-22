from pathlib import Path

from wyndis_ai.state.changes.comparison import compare, fingerprint_of
from wyndis_ai.state.changes.format import Changes
from wyndis_ai.state.folder import State


def _fingerprints_in(state: State) -> dict[str, str | None]:
    return {path: fingerprint_of(state.file_of(path)) for path in state.paths()}


def write_changes(before: Path, after: Path, folder: Path) -> None:
    """Writes into a new folder the changes that turn the files of the state at `before` into those of the state at
    `after`, listing only the paths whose files differ."""
    after_state = State(after)
    fingerprints_before = _fingerprints_in(State(before))
    difference = compare(fingerprints_before, _fingerprints_in(after_state))
    with_content = [*difference.replaced, *difference.created]
    changes = Changes(
        fingerprints_before={path: fingerprints_before.get(path) for path in difference.paths},
        contents_after={path: after_state.file_of(path).read_bytes() for path in with_content},
    )
    changes.write(folder)
