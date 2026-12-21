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


def _keys_under(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


@dataclass(frozen=True)
class Changes:
    """A folder of changes to a state: `fingerprints.json` maps each key to the fingerprint of its file as the
    changes found it, null for a file that did not exist, and `files/<key>` holds the content each key is to have;
    a key without one there is to be deleted."""

    folder: Path
    fingerprints_before: dict[str, str | None]

    @classmethod
    def read(cls, folder: Path) -> Self:
        try:
            fingerprints = msgspec.json.decode((folder / _FINGERPRINTS_FILE).read_bytes(), type=dict[str, str | None])
        except msgspec.DecodeError as error:
            raise MergeError(f"{_FINGERPRINTS_FILE}: {error}") from error
        unlisted = [key for key in _keys_under(folder / _FILES_FOLDER) if key not in fingerprints]
        if unlisted:
            raise MergeError(f"not in {_FINGERPRINTS_FILE}, so nothing was merged: {', '.join(unlisted)}")
        return cls(folder, fingerprints)

    def content_of(self, key: str) -> bytes | None:
        file = self.folder / _FILES_FOLDER / key
        return file.read_bytes() if file.is_file() else None


@dataclass(frozen=True)
class Merged:
    replaced: list[str]
    created: list[str]
    deleted: list[str]


def merge(state: State, changes: Changes) -> Merged:
    """Makes every change under the state's lock, or none when a file it changes is no longer as the changes found
    it. A file whose new content is the content it had then is left alone, whatever happened to it since."""
    contents = {key: changes.content_of(key) for key in changes.fingerprints_before}
    _refuse_what_is_not_a_key(state, list(contents))
    merged = _sort_out(changes.fingerprints_before, contents)
    with state.lock():
        _refuse_what_changed_since(state, merged, changes.fingerprints_before)
        _make(state, merged, contents)
    return merged


def _refuse_what_is_not_a_key(state: State, keys: list[str]) -> None:
    refused = sorted(key for key in keys if not state.is_valid_key(key))
    if refused:
        raise MergeError(f"not a key of a file in the state, so nothing was merged: {', '.join(refused)}")


def _sort_out(fingerprints_before: dict[str, str | None], contents: dict[str, bytes | None]) -> Merged:
    replaced: list[str] = []
    created: list[str] = []
    deleted: list[str] = []
    for key in sorted(contents):
        match fingerprints_before[key], contents[key]:
            case None, None:
                pass
            case None, bytes():
                created.append(key)
            case str(), None:
                deleted.append(key)
            case str(before), bytes(content):
                if hashlib.sha256(content).hexdigest() != before:
                    replaced.append(key)
    return Merged(replaced, created, deleted)


def _refuse_what_changed_since(state: State, merged: Merged, fingerprints_before: dict[str, str | None]) -> None:
    changed_keys = sorted([*merged.replaced, *merged.created, *merged.deleted])
    changed = [key for key in changed_keys if fingerprint_of(state.file_of(key)) != fingerprints_before[key]]
    if changed:
        raise MergeError(f"no longer as the changes found it, so nothing was merged: {', '.join(changed)}")


def _make(state: State, merged: Merged, contents: dict[str, bytes | None]) -> None:
    for key in [*merged.replaced, *merged.created]:
        content = contents[key]
        if content is not None:
            write_in_one_rename(state.file_of(key), content)
    for key in merged.deleted:
        state.delete(key)
