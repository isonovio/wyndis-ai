import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.state.files import write_in_one_rename
from wyndis_ai.state.folder import State

_FINGERPRINTS_FILE = "fingerprints.json"
_FILES_FOLDER = "files"


class MergeError(Exception):
    pass


def fingerprint_of(file: Path) -> str | None:
    """The SHA-256 of a file's content in hex, or None when there is no such file."""
    return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None


def _paths_under(folder: Path) -> list[str]:
    return sorted(file.relative_to(folder).as_posix() for file in folder.rglob("*") if file.is_file())


@dataclass(frozen=True)
class Changes:
    """A folder of changes to a state: `fingerprints.json` maps each path to the fingerprint of its file as the
    changes found it, null for a file that did not exist, and `files/<path>` holds the content each path is to have;
    a path without one there is to be deleted."""

    folder: Path
    fingerprints_before: dict[str, str | None]

    @classmethod
    def read(cls, folder: Path) -> Self:
        try:
            fingerprints = msgspec.json.decode((folder / _FINGERPRINTS_FILE).read_bytes(), type=dict[str, str | None])
        except msgspec.DecodeError as error:
            raise MergeError(f"{_FINGERPRINTS_FILE}: {error}") from error
        unlisted = [path for path in _paths_under(folder / _FILES_FOLDER) if path not in fingerprints]
        if unlisted:
            raise MergeError(f"not in {_FINGERPRINTS_FILE}, so nothing was merged: {', '.join(unlisted)}")
        return cls(folder, fingerprints)

    def content_of(self, path: str) -> bytes | None:
        file = self.folder / _FILES_FOLDER / path
        return file.read_bytes() if file.is_file() else None


@dataclass(frozen=True)
class Merged:
    replaced: list[str]
    created: list[str]
    deleted: list[str]


def merge(state: State, changes: Changes) -> Merged:
    """Makes every change under the state's lock, or none when a file it changes is no longer as the changes found
    it. A file whose new content is the content it had then is left alone, whatever happened to it since."""
    contents = {path: changes.content_of(path) for path in changes.fingerprints_before}
    _refuse_what_is_not_a_path(state, list(contents))
    merged = _sort_out(changes.fingerprints_before, contents)
    with state.lock():
        _refuse_what_changed_since(state, merged, changes.fingerprints_before)
        _commit(state, merged, contents)
    return merged


def _refuse_what_is_not_a_path(state: State, paths: list[str]) -> None:
    refused = sorted(path for path in paths if not state.is_valid_path(path))
    if refused:
        raise MergeError(f"not a path of a file in the state, so nothing was merged: {', '.join(refused)}")


def _sort_out(fingerprints_before: dict[str, str | None], contents: dict[str, bytes | None]) -> Merged:
    replaced: list[str] = []
    created: list[str] = []
    deleted: list[str] = []
    for path in sorted(contents):
        match fingerprints_before[path], contents[path]:
            case None, None:
                pass
            case None, bytes():
                created.append(path)
            case str(), None:
                deleted.append(path)
            case str(before), bytes(content):
                if hashlib.sha256(content).hexdigest() != before:
                    replaced.append(path)
    return Merged(replaced, created, deleted)


def _refuse_what_changed_since(state: State, merged: Merged, fingerprints_before: dict[str, str | None]) -> None:
    changed_paths = sorted([*merged.replaced, *merged.created, *merged.deleted])
    changed = [path for path in changed_paths if fingerprint_of(state.file_of(path)) != fingerprints_before[path]]
    if changed:
        raise MergeError(f"no longer as the changes found it, so nothing was merged: {', '.join(changed)}")


def _commit(state: State, merged: Merged, contents: dict[str, bytes | None]) -> None:
    for path in [*merged.replaced, *merged.created]:
        content = contents[path]
        if content is not None:
            write_in_one_rename(state.file_of(path), content)
    for path in merged.deleted:
        state.delete(path)
