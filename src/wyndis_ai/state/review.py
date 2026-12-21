import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.notes.store import is_notes_file
from wyndis_ai.state.backup.files import belongs_in_backup
from wyndis_ai.state.lock import MemoryLock
from wyndis_ai.state.partial_files import write_in_one_rename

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
class MemoryFiles:
    """The digests and notes in the data folder: the only files a review may change."""

    data_folder: Path
    digest_files: frozenset[Path]
    notes_folders: frozenset[Path]

    def file_of(self, key: str) -> Path:
        return self.data_folder / key

    def contains(self, key: str) -> bool:
        if not belongs_in_backup(key):
            return False
        file = self.file_of(key)
        in_notes = (
            file.is_relative_to(folder) and is_notes_file(file.relative_to(folder)) for folder in self.notes_folders
        )
        return file in self.digest_files or any(in_notes)


@dataclass(frozen=True)
class ImportedPush:
    replaced: list[str]
    created: list[str]
    deleted: list[str]


@dataclass(frozen=True)
class MemoryImporter:
    memory_files: MemoryFiles
    memory_lock: MemoryLock
    storage: ObjectStorage | None

    async def import_push(self, push: ReviewPush) -> ImportedPush:
        """Makes every edit of the push, or none when a file changed since it was pulled; deletes in the bucket too."""
        contents = {key: push.content_of(key) for key in push.pulled_fingerprints}
        self._refuse_what_is_not_memory(list(contents))
        self._refuse_what_is_not_text(contents)
        async with self.memory_lock.held():
            self._refuse_what_changed_since_the_pull(push.pulled_fingerprints)
            imported = self._sort_out(push.pulled_fingerprints, contents)
            await self._delete_in_the_bucket(imported.deleted)
            self._write_on_disk(imported, contents)
        return imported

    def _refuse_what_is_not_memory(self, keys: list[str]) -> None:
        refused = sorted(key for key in keys if not self.memory_files.contains(key))
        if refused:
            raise ReviewPushError(f"not a digest or notes file, so nothing was imported: {', '.join(refused)}")

    def _refuse_what_is_not_text(self, contents: dict[str, bytes | None]) -> None:
        refused = sorted(key for key, content in contents.items() if content is not None and not _is_utf8(content))
        if refused:
            raise ReviewPushError(f"not UTF-8 text, so nothing was imported: {', '.join(refused)}")

    def _refuse_what_changed_since_the_pull(self, pulled_fingerprints: dict[str, str | None]) -> None:
        changed = sorted(
            key
            for key, pulled in pulled_fingerprints.items()
            if fingerprint_of(self.memory_files.file_of(key)) != pulled
        )
        if changed:
            raise ReviewPushError(f"changed here since the pull, so nothing was imported: {', '.join(changed)}")

    def _sort_out(self, pulled_fingerprints: dict[str, str | None], contents: dict[str, bytes | None]) -> ImportedPush:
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

    async def _delete_in_the_bucket(self, keys: list[str]) -> None:
        if self.storage is None:
            return
        for key in keys:
            await self.storage.delete(key)

    def _write_on_disk(self, imported: ImportedPush, contents: dict[str, bytes | None]) -> None:
        to_write = {*imported.replaced, *imported.created}
        for key, content in contents.items():
            if key in to_write and content is not None:
                file = self.memory_files.file_of(key)
                file.parent.mkdir(parents=True, exist_ok=True)
                write_in_one_rename(file, content)
        for key in imported.deleted:
            self.memory_files.file_of(key).unlink()


def _is_utf8(content: bytes) -> bool:
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True
