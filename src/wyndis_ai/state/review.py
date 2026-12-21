import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.state.backup.files import belongs_in_backup
from wyndis_ai.state.folder import Batch, State

_FINGERPRINTS_FILE = "fingerprints.json"
_FILES_FOLDER = "files"


class ReviewPushError(Exception):
    pass


def fingerprint_of(file: Path) -> str | None:
    """The SHA-256 of a file's content in hex, or None when there is no such file."""
    return hashlib.sha256(file.read_bytes()).hexdigest() if file.is_file() else None


def _keys_under(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


@dataclass(frozen=True)
class ReviewPush:
    """A folder of edits: `fingerprints.json` maps each key to the fingerprint of its file as pulled, null for
    a file that did not exist, and `files/<key>` holds the content each key is to have; a key without one there
    is to be deleted."""

    folder: Path
    pulled_fingerprints: dict[str, str | None]

    @classmethod
    def read(cls, folder: Path) -> Self:
        try:
            fingerprints = msgspec.json.decode((folder / _FINGERPRINTS_FILE).read_bytes(), type=dict[str, str | None])
        except msgspec.DecodeError as error:
            raise ReviewPushError(f"{_FINGERPRINTS_FILE}: {error}") from error
        unlisted = [key for key in _keys_under(folder / _FILES_FOLDER) if key not in fingerprints]
        if unlisted:
            raise ReviewPushError(f"not in {_FINGERPRINTS_FILE}, so nothing was imported: {', '.join(unlisted)}")
        return cls(folder, fingerprints)

    def content_of(self, key: str) -> bytes | None:
        file = self.folder / _FILES_FOLDER / key
        return file.read_bytes() if file.is_file() else None


@dataclass(frozen=True)
class ImportedPush:
    replaced: list[str]
    created: list[str]
    deleted: list[str]


@dataclass(frozen=True)
class MemoryImporter:
    """Takes a push into the data folder without knowing what its files hold: any file the backup keeps may be
    replaced, created or deleted, as long as it is as it was pulled."""

    state: State

    def import_push(self, push: ReviewPush) -> ImportedPush:
        """Makes every edit of the push in one batch, or none when a file it edits changed since it was pulled.
        A file pushed as it was pulled is left alone, whatever happened to it here since."""
        contents = {key: push.content_of(key) for key in push.pulled_fingerprints}
        self._refuse_what_the_backup_leaves_out(list(contents))
        imported = _sort_out(push.pulled_fingerprints, contents)
        with self.state.batch() as batch:
            self._refuse_what_changed_since_the_pull(imported, push.pulled_fingerprints)
            self._make(imported, contents, batch)
        return imported

    def _refuse_what_the_backup_leaves_out(self, keys: list[str]) -> None:
        refused = sorted(key for key in keys if not belongs_in_backup(key))
        if refused:
            raise ReviewPushError(f"not a file the backup keeps, so nothing was imported: {', '.join(refused)}")

    def _refuse_what_changed_since_the_pull(
        self, imported: ImportedPush, pulled_fingerprints: dict[str, str | None]
    ) -> None:
        edited = sorted([*imported.replaced, *imported.created, *imported.deleted])
        changed = [key for key in edited if fingerprint_of(self.state.file_of(key)) != pulled_fingerprints[key]]
        if changed:
            raise ReviewPushError(f"changed here since the pull, so nothing was imported: {', '.join(changed)}")

    def _make(self, imported: ImportedPush, contents: dict[str, bytes | None], batch: Batch) -> None:
        for key in [*imported.replaced, *imported.created]:
            content = contents[key]
            if content is not None:
                batch.write(self.state.file_of(key), content)
        for key in imported.deleted:
            batch.delete(self.state.file_of(key))


def _sort_out(pulled_fingerprints: dict[str, str | None], contents: dict[str, bytes | None]) -> ImportedPush:
    replaced: list[str] = []
    created: list[str] = []
    deleted: list[str] = []
    for key in sorted(contents):
        match pulled_fingerprints[key], contents[key]:
            case None, None:
                pass
            case None, bytes():
                created.append(key)
            case str(), None:
                deleted.append(key)
            case str(pulled), bytes(content):
                if hashlib.sha256(content).hexdigest() != pulled:
                    replaced.append(key)
    return ImportedPush(replaced, created, deleted)
