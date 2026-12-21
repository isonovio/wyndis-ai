import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import obstore
from obstore.store import MemoryStore, S3Store

from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.state.backup.manifest import Manifest
from wyndis_ai.state.backup.service import BackupService
from wyndis_ai.state.lock import MemoryLock
from wyndis_ai.state.partial_files import partial_file_for

_LOGGER = "wyndis_ai.state.backup.service"
_SEGMENT = "chat/alice/20261219T190000Z.jsonl"
_DIGEST = "chat/alice/20261219T190000Z.md"
_ANSWERS = "answers/2026-12-19.jsonl"


def _storage_nothing_listens_to() -> ObjectStorage:
    store = S3Store(
        "test-bucket",
        endpoint="http://127.0.0.1:9",
        region="auto",
        access_key_id="test-key-id",
        secret_access_key="test-secret",
        client_options={"allow_http": True},
        retry_config={"max_retries": 0},
    )
    return ObjectStorage(store)


class BackupServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = self.root / "data"
        self.bucket = MemoryStore()
        self.storage = ObjectStorage(self.bucket)
        lock_folder = tempfile.TemporaryDirectory()
        self.addCleanup(lock_folder.cleanup)
        self.memory_lock = MemoryLock(Path(lock_folder.name) / ".memory.lock")
        self.uploaded = self.keys_uploaded_from_now_on()

    def keys_uploaded_from_now_on(self) -> list[str]:
        uploaded: list[str] = []
        upload = ObjectStorage.upload_file

        async def record_and_upload(storage: ObjectStorage, file: Path, key: str) -> None:
            uploaded.append(key)
            await upload(storage, file, key)

        patcher = patch.object(ObjectStorage, "upload_file", record_and_upload)
        patcher.start()
        self.addCleanup(patcher.stop)
        return uploaded

    def service(self, storage: ObjectStorage | None = None, seconds_between_uploads: float = 60) -> BackupService:
        manifest = Manifest.load(self.data / ".backup-manifest.json")
        return BackupService(self.data, storage or self.storage, manifest, self.memory_lock, seconds_between_uploads)

    def write(self, key: str, content: bytes) -> Path:
        file = self.data / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        return file

    async def store(self, key: str, content: bytes) -> None:
        await obstore.put_async(self.bucket, key, content)

    async def stored_content(self, key: str) -> bytes:
        target = self.root / "downloaded"
        await self.storage.download_file(key, target)
        return target.read_bytes()

    def files(self) -> list[str]:
        return sorted(path.relative_to(self.data).as_posix() for path in self.data.rglob("*") if path.is_file())


class UploadTests(BackupServiceTests):
    async def test_uploads_only_once_nobody_else_holds_the_memory_lock(self) -> None:
        self.write(_SEGMENT, b"one\n")
        async with self.memory_lock.held():
            uploading = asyncio.create_task(self.service().upload_changed_files())
            await asyncio.sleep(0.3)
            self.assertEqual(self.uploaded, [])
        await uploading
        self.assertEqual(self.uploaded, [_SEGMENT])

    async def test_uploads_every_file_under_its_path_in_the_data_folder(self) -> None:
        self.write(_SEGMENT, b"one\n")
        self.write(_ANSWERS, b"answer\n")
        await self.service().upload_changed_files()
        self.assertEqual(sorted(await self.storage.list_keys()), [_ANSWERS, _SEGMENT])
        self.assertEqual(await self.stored_content(_SEGMENT), b"one\n")

    async def test_uploads_only_the_files_that_changed_since_the_last_upload(self) -> None:
        segment = self.write(_SEGMENT, b"one\n")
        self.write(_DIGEST, b"digest")
        service = self.service()
        await service.upload_changed_files()
        await service.upload_changed_files()
        self.assertEqual(sorted(self.uploaded), [_SEGMENT, _DIGEST])
        with segment.open("ab") as appended:
            appended.write(b"two\n")
        await service.upload_changed_files()
        self.assertEqual(self.uploaded[2:], [_SEGMENT])
        self.assertEqual(await self.stored_content(_SEGMENT), b"one\ntwo\n")

    async def test_remembers_what_it_uploaded_when_started_again(self) -> None:
        self.write(_SEGMENT, b"one\n")
        await self.service().upload_changed_files()
        await self.service().upload_changed_files()
        self.assertEqual(self.uploaded, [_SEGMENT])

    async def test_dot_files_are_not_uploaded(self) -> None:
        digest = self.write(_DIGEST, b"digest")
        partial_file_for(digest).write_bytes(b"half a digest")
        await self.service().upload_changed_files()
        self.assertEqual(await self.storage.list_keys(), [_DIGEST])
        self.assertEqual(self.files(), [".backup-manifest.json", "chat/alice/.20261219T190000Z.md.partial", _DIGEST])

    async def test_a_failed_upload_is_logged_and_retried_while_the_others_go_through(self) -> None:
        self.write(_SEGMENT, b"one\n")
        self.write(_DIGEST, b"digest")
        upload = ObjectStorage.upload_file

        async def refuse_the_segment(storage: ObjectStorage, file: Path, key: str) -> None:
            if key == _SEGMENT:
                raise ObjectStorageError("refused")
            await upload(storage, file, key)

        service = self.service()
        with patch.object(ObjectStorage, "upload_file", refuse_the_segment), self.assertLogs(_LOGGER) as logs:
            await service.upload_changed_files()
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{_SEGMENT}: upload failed and will be retried: refused"])
        self.assertEqual(await self.storage.list_keys(), [_DIGEST])
        await service.upload_changed_files()
        self.assertEqual(sorted(await self.storage.list_keys()), [_SEGMENT, _DIGEST])

    async def test_keeps_uploading_on_its_timer(self) -> None:
        task = asyncio.create_task(self.service(seconds_between_uploads=0.01).keep_uploading())
        self.write(_SEGMENT, b"one\n")
        async with asyncio.timeout(10):
            while _SEGMENT not in await self.storage.list_keys():
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class RestoreTests(BackupServiceTests):
    async def test_restores_only_once_nobody_else_holds_the_memory_lock(self) -> None:
        await self.store(_SEGMENT, b"one\n")
        async with self.memory_lock.held():
            restoring = asyncio.create_task(self.service().restore_missing_files())
            await asyncio.sleep(0.3)
            self.assertFalse((self.data / _SEGMENT).exists())
        await restoring
        self.assertEqual((self.data / _SEGMENT).read_bytes(), b"one\n")

    async def test_restores_the_files_the_disk_lacks(self) -> None:
        await self.store(_SEGMENT, b"one\n")
        await self.store(_DIGEST, b"digest")
        self.write(_DIGEST, b"digest already here")
        with self.assertLogs(_LOGGER, "INFO") as logs:
            await self.service().restore_missing_files()
        self.assertEqual(logs.output, [f"INFO:{_LOGGER}:{_SEGMENT}: restored"])
        self.assertEqual((self.data / _SEGMENT).read_bytes(), b"one\n")
        self.assertEqual((self.data / _DIGEST).read_bytes(), b"digest already here")
        self.assertEqual(self.files(), [".backup-manifest.json", _SEGMENT, _DIGEST])

    async def test_a_restored_file_is_not_uploaded_again(self) -> None:
        await self.store(_SEGMENT, b"one\n")
        service = self.service()
        await service.restore_missing_files()
        await service.upload_changed_files()
        self.assertEqual(self.uploaded, [])

    async def test_keys_that_do_not_belong_in_the_data_folder_are_not_restored(self) -> None:
        listed = ["../outside.jsonl", "chat/.hidden/a.jsonl"]
        download = AsyncMock()
        with (
            patch.object(ObjectStorage, "list_keys", AsyncMock(return_value=listed)),
            patch.object(ObjectStorage, "download_file", download),
        ):
            await self.service().restore_missing_files()
        download.assert_not_awaited()
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["data"])
        self.assertEqual(self.files(), [".backup-manifest.json"])

    async def test_a_failed_download_is_raised_and_leaves_neither_that_file_nor_a_manifest(self) -> None:
        await self.store(_ANSWERS, b"answer\n")
        await self.store(_SEGMENT, b"one\n")
        download = ObjectStorage.download_file

        async def fail_halfway_through_the_segment(storage: ObjectStorage, key: str, file: Path) -> None:
            if key != _SEGMENT:
                return await download(storage, key, file)
            file.write_bytes(b"on")
            raise ObjectStorageError("connection lost")

        refused = f"refusing to start without a file .*: {_SEGMENT}: connection lost"
        with patch.object(ObjectStorage, "download_file", fail_halfway_through_the_segment):
            with self.assertRaisesRegex(ObjectStorageError, refused):
                await self.service().restore_missing_files()
        self.assertEqual(self.files(), [_ANSWERS])

    async def test_the_next_restore_downloads_what_a_failed_one_left(self) -> None:
        await self.store(_ANSWERS, b"answer\n")
        await self.store(_SEGMENT, b"one\n")
        failure = AsyncMock(side_effect=ObjectStorageError("connection lost"))
        with patch.object(ObjectStorage, "download_file", failure), self.assertRaises(ObjectStorageError):
            await self.service().restore_missing_files()
        await self.service().restore_missing_files()
        self.assertEqual(self.files(), [".backup-manifest.json", _ANSWERS, _SEGMENT])

    async def test_on_a_disk_never_synced_storage_that_cannot_be_reached_is_raised(self) -> None:
        self.write(_SEGMENT, b"one\n")
        refused = "refusing to start on a disk that was never synced with the backup: the bucket could not be listed: "
        with self.assertRaisesRegex(ObjectStorageError, refused):
            await self.service(_storage_nothing_listens_to()).restore_missing_files()
        self.assertEqual(self.files(), [_SEGMENT])

    async def test_on_a_disk_synced_before_storage_that_cannot_be_reached_is_logged_and_restores_nothing(self) -> None:
        await self.service().restore_missing_files()
        with self.assertLogs(_LOGGER, "ERROR") as logs:
            await self.service(_storage_nothing_listens_to()).restore_missing_files()
        self.assertIn("nothing restored: ", logs.output[0])
        self.assertEqual(self.files(), [".backup-manifest.json"])

    async def test_a_file_the_bucket_no_longer_has_is_uploaded_again_after_the_next_restore(self) -> None:
        self.write(_SEGMENT, b"one\n")
        await self.service().upload_changed_files()
        self.storage = ObjectStorage(MemoryStore())
        emptied = self.service()
        await emptied.upload_changed_files()
        self.assertEqual(await self.storage.list_keys(), [])
        await emptied.restore_missing_files()
        await emptied.upload_changed_files()
        self.assertEqual(await self.storage.list_keys(), [_SEGMENT])
