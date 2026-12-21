import asyncio
import contextlib
import logging
from dataclasses import dataclass
from typing import NoReturn

from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.state.backup.manifest import FileStamp, Manifest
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
            stored_paths = set(await self.storage.list_keys())
        except ObjectStorageError as error:
            if not self.manifest.has_been_saved():
                raise ObjectStorageError(f"{_NEVER_SYNCED}: the bucket could not be listed: {error}") from error
            _LOG.error("nothing restored: %s", error)
            return
        self.manifest.keep_only(stored_paths)
        for path in self._paths_without_a_file(stored_paths - set(self.state.deleted_paths())):
            await self._download(path)
        self.manifest.save()

    async def upload_changed_files(self) -> None:
        deleted = await self._delete_what_was_deleted()
        unsynced = self.manifest.unsynced(self._file_stamps())
        for path, stamp in unsynced.items():
            await self._upload(path, stamp)
        if deleted or unsynced:
            self.manifest.save()

    async def keep_uploading(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.seconds_between_uploads)
            await self.upload_changed_files()

    async def _delete_what_was_deleted(self) -> list[str]:
        """Removes the copy of each file deleted on purpose, unless it has been written again since."""
        deleted = self.state.deleted_paths()
        for path in deleted:
            if not self.state.file_of(path).exists():
                try:
                    await self.storage.delete(path)
                except ObjectStorageError as error:
                    _LOG.warning("%s: deletion failed and will be retried: %s", path, error)
                    continue
                self.manifest.forget(path)
                _LOG.info("%s: deleted", path)
            self.state.forget_deletion(path)
        return deleted

    def _file_stamps(self) -> dict[str, FileStamp]:
        """The stamp of each file in the state, leaving out a file deleted since it was listed."""
        stamps: dict[str, FileStamp] = {}
        for path in self.state.paths():
            with contextlib.suppress(FileNotFoundError):
                stamps[path] = FileStamp.of(self.state.file_of(path))
        return stamps

    def _paths_without_a_file(self, paths: set[str]) -> list[str]:
        return sorted(
            path for path in paths if self.state.is_valid_path(path) and not self.state.file_of(path).exists()
        )

    async def _download(self, path: str) -> None:
        file = self.state.file_of(path)
        partial = partial_file_for(file)
        file.parent.mkdir(parents=True, exist_ok=True)
        try:
            await self.storage.download_file(path, partial)
        except ObjectStorageError as error:
            partial.unlink(missing_ok=True)
            raise ObjectStorageError(f"{_MISSING_A_FILE}: {path}: {error}") from error
        partial.replace(file)
        self.manifest.record(path, FileStamp.of(file))
        _LOG.info("%s: restored", path)

    async def _upload(self, path: str, stamp: FileStamp) -> None:
        """Skips a file deleted since the scan; the next pass carries out its deletion."""
        try:
            await self.storage.upload_file(self.state.file_of(path), path)
        except FileNotFoundError:
            return
        except ObjectStorageError as error:
            _LOG.warning("%s: upload failed and will be retried: %s", path, error)
            return
        self.manifest.record(path, stamp)
