import asyncio
import contextlib
import logging
from dataclasses import dataclass
from typing import NoReturn

from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.state.backup.manifest import FileState, Manifest
from wyndis_ai.state.files import partial_file_for
from wyndis_ai.state.folder import State

_LOG = logging.getLogger(__name__)
_NEVER_SYNCED = "refusing to start on a disk that was never synced with the backup"
_MISSING_A_FILE = "refusing to start without a file that the backup has and the disk lacks"


@dataclass(frozen=True)
class BackupService:
    state: State
    storage: ObjectStorage
    manifest: Manifest
    seconds_between_uploads: float

    async def restore_missing_files(self) -> None:
        try:
            stored_keys = set(await self.storage.list_keys())
        except ObjectStorageError as error:
            if not self.manifest.has_been_saved():
                raise ObjectStorageError(f"{_NEVER_SYNCED}: the bucket could not be listed: {error}") from error
            _LOG.error("nothing restored: %s", error)
            return
        self.manifest.keep_only(stored_keys)
        for key in self._keys_without_a_file(stored_keys - set(self.state.deleted_keys())):
            await self._download(key)
        self.manifest.save()

    async def upload_changed_files(self) -> None:
        deleted = await self._delete_what_was_deleted()
        unsynced = self.manifest.unsynced(self._file_states())
        for key, file_state in unsynced.items():
            await self._upload(key, file_state)
        if deleted or unsynced:
            self.manifest.save()

    async def keep_uploading(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.seconds_between_uploads)
            await self.upload_changed_files()

    async def _delete_what_was_deleted(self) -> list[str]:
        """Removes the copy of each file deleted on purpose, unless it has been written again since."""
        deleted = self.state.deleted_keys()
        for key in deleted:
            if not self.state.file_of(key).exists():
                try:
                    await self.storage.delete(key)
                except ObjectStorageError as error:
                    _LOG.warning("%s: deletion failed and will be retried: %s", key, error)
                    continue
                self.manifest.forget(key)
                _LOG.info("%s: deleted", key)
            self.state.forget_deletion(key)
        return deleted

    def _file_states(self) -> dict[str, FileState]:
        """The state of each file in the state, leaving out a file deleted since it was listed."""
        states: dict[str, FileState] = {}
        for key in self.state.keys():
            with contextlib.suppress(FileNotFoundError):
                states[key] = FileState.of(self.state.file_of(key))
        return states

    def _keys_without_a_file(self, keys: set[str]) -> list[str]:
        return sorted(key for key in keys if self.state.is_valid_key(key) and not self.state.file_of(key).exists())

    async def _download(self, key: str) -> None:
        file = self.state.file_of(key)
        partial = partial_file_for(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self.storage.download_file(key, partial)
        except ObjectStorageError as error:
            partial.unlink(missing_ok=True)
            raise ObjectStorageError(f"{_MISSING_A_FILE}: {key}: {error}") from error
        partial.replace(file)
        self.manifest.record(key, FileState.of(file))
        _LOG.info("%s: restored", key)

    async def _upload(self, key: str, file_state: FileState) -> None:
        """Skips a file deleted since the scan; the next pass carries out its deletion."""
        try:
            await self.storage.upload_file(self.state.file_of(key), key)
        except FileNotFoundError:
            return
        except ObjectStorageError as error:
            _LOG.warning("%s: upload failed and will be retried: %s", key, error)
            return
        self.manifest.record(key, file_state)
