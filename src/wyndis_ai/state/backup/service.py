import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.state.backup.files import FileState, belongs_in_backup, file_states
from wyndis_ai.state.backup.manifest import Manifest
from wyndis_ai.state.lock import MemoryLock
from wyndis_ai.state.partial_files import partial_file_for

_LOG = logging.getLogger(__name__)
_NEVER_SYNCED = "refusing to start on a disk that was never synced with the backup"
_MISSING_A_FILE = "refusing to start without a file that the backup has and the disk lacks"


@dataclass(frozen=True)
class BackupService:
    data_folder: Path
    storage: ObjectStorage
    manifest: Manifest
    memory_lock: MemoryLock
    seconds_between_uploads: float

    async def restore_missing_files(self) -> None:
        async with self.memory_lock.held():
            await self._restore_missing_files()

    async def upload_changed_files(self) -> None:
        async with self.memory_lock.held():
            await self._upload_changed_files()

    async def keep_uploading(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.seconds_between_uploads)
            await self.upload_changed_files()

    async def _restore_missing_files(self) -> None:
        try:
            stored_keys = set(await self.storage.list_keys())
        except ObjectStorageError as error:
            if not self.manifest.has_been_saved():
                raise ObjectStorageError(f"{_NEVER_SYNCED}: the bucket could not be listed: {error}") from error
            _LOG.error("nothing restored: %s", error)
            return
        self.manifest.keep_only(stored_keys)
        for key in self._keys_without_a_file(stored_keys):
            await self._download(key)
        self.manifest.save()

    async def _upload_changed_files(self) -> None:
        unsynced = self.manifest.unsynced(file_states(self.data_folder))
        for key, state in unsynced.items():
            await self._upload(key, state)
        if unsynced:
            self.manifest.save()

    def _keys_without_a_file(self, keys: set[str]) -> list[str]:
        return sorted(key for key in keys if belongs_in_backup(key) and not (self.data_folder / key).exists())

    async def _download(self, key: str) -> None:
        file = self.data_folder / key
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

    async def _upload(self, key: str, state: FileState) -> None:
        try:
            await self.storage.upload_file(self.data_folder / key, key)
        except ObjectStorageError as error:
            _LOG.warning("%s: upload failed and will be retried: %s", key, error)
            return
        self.manifest.record(key, state)
