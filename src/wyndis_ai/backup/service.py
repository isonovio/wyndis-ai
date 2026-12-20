import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from wyndis_ai.backup.files import FileState, belongs_in_backup, file_states
from wyndis_ai.backup.manifest import Manifest
from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.partial_files import partial_file_for

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class BackupService:
    data_folder: Path
    storage: ObjectStorage
    manifest: Manifest
    seconds_between_uploads: float

    async def restore_missing_files(self) -> None:
        try:
            stored_keys = {stored.key for stored in await self.storage.list_objects()}
        except ObjectStorageError as error:
            _LOG.error("nothing restored: %s", error)
            return
        self.manifest.keep_only(stored_keys)
        for key in self._keys_without_a_file(stored_keys):
            await self._download(key)
        self.manifest.save()

    async def upload_changed_files(self) -> None:
        unsynced = self.manifest.unsynced(file_states(self.data_folder))
        for key, state in unsynced.items():
            await self._upload(key, state)
        if unsynced:
            self.manifest.save()

    async def keep_uploading(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.seconds_between_uploads)
            await self.upload_changed_files()

    def _keys_without_a_file(self, keys: set[str]) -> list[str]:
        return sorted(key for key in keys if belongs_in_backup(key) and not (self.data_folder / key).exists())

    async def _download(self, key: str) -> None:
        file = self.data_folder / key
        partial = partial_file_for(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            stored = await self.storage.download_file(key, partial)
        except ObjectStorageError as error:
            partial.unlink(missing_ok=True)
            _LOG.warning("%s: not restored: %s", key, error)
            return
        partial.replace(file)
        self.manifest.record(key, FileState.of(file), stored.etag)
        _LOG.info("%s: restored", key)

    async def _upload(self, key: str, state: FileState) -> None:
        try:
            stored = await self.storage.upload_file(self.data_folder / key, key)
        except ObjectStorageError as error:
            _LOG.warning("%s: upload failed and will be retried: %s", key, error)
            return
        self.manifest.record(key, state, stored.etag)
