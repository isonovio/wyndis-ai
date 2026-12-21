import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import obstore
from obstore.store import MemoryStore, S3Store

from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.state.backup.manifest import FileStamp, Manifest
from wyndis_ai.state.backup.service import BackupService
from wyndis_ai.state.files import partial_file_for
from wyndis_ai.state.folder import State

_LOGGER = "wyndis_ai.state.backup.service"
_SEGMENT = "chat/alice/20261219T190000Z.jsonl"
_DIGEST = "chat/alice/20261219T190000Z.md"
_ANSWERS = "answers/2026-12-19.jsonl"
_NOTES = "notes/alice/viewers/viewer_one-1001.md"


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
        self.data = self.root / "state"
        self.manifest_file = self.root / "backup-manifest.json"
        self.bucket = MemoryStore()
        self.storage = ObjectStorage(self.bucket)
        self.state = State(self.data)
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
        manifest = Manifest.load(self.manifest_file)
        return BackupService(self.state, storage or self.storage, manifest, seconds_between_uploads)

    def write(self, path: str, content: bytes) -> Path:
        file = self.data / path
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
        return sorted(file.relative_to(self.data).as_posix() for file in self.data.rglob("*") if file.is_file())

    def delete_on_purpose(self, path: str) -> None:
        self.state.delete(path)


class UploadTests(BackupServiceTests):
    async def test_deletes_the_copy_of_a_file_deleted_on_purpose_and_forgets_the_deletion(self) -> None:
        self.write(_NOTES, b"2026-12-01 10:00 likes tea\n")
        self.write(_SEGMENT, b"one\n")
        service = self.service()
        await service.upload_changed_files()
        self.delete_on_purpose(_NOTES)
        with self.assertLogs(_LOGGER, "INFO") as logs:
            await service.upload_changed_files()
        self.assertEqual(logs.output, [f"INFO:{_LOGGER}:{_NOTES}: deleted"])
        self.assertEqual(await self.storage.list_keys(), [_SEGMENT])
        self.assertEqual(self.state.deleted_paths(), [])
        self.assertNotIn(_NOTES, Manifest.load(self.manifest_file).stamps)

    async def test_keeps_the_copy_of_a_file_written_again_after_its_deletion(self) -> None:
        self.write(_NOTES, b"2026-12-01 10:00 likes tea\n")
        service = self.service()
        await service.upload_changed_files()
        self.delete_on_purpose(_NOTES)
        self.write(_NOTES, b"2026-12-09 10:00 likes coffee\n")
        await service.upload_changed_files()
        self.assertEqual(await self.stored_content(_NOTES), b"2026-12-09 10:00 likes coffee\n")
        self.assertEqual(self.state.deleted_paths(), [])

    async def test_a_failed_deletion_is_logged_and_tried_again_on_the_next_pass(self) -> None:
        self.write(_NOTES, b"x\n")
        self.delete_on_purpose(_NOTES)
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            await self.service(storage=_storage_nothing_listens_to()).upload_changed_files()
        self.assertIn(f"{_NOTES}: deletion failed and will be retried", logs.output[0])
        self.assertEqual(self.state.deleted_paths(), [_NOTES])

    async def test_a_file_gone_since_it_was_listed_is_skipped(self) -> None:
        with patch.object(State, "paths", return_value=[_NOTES]):
            await self.service().upload_changed_files()
        self.assertEqual(self.uploaded, [])

    async def test_a_file_gone_since_the_scan_is_skipped(self) -> None:
        gone = {_NOTES: FileStamp(1, 1)}
        with patch.object(BackupService, "_file_stamps", return_value=gone):
            await self.service().upload_changed_files()
        self.assertEqual(self.uploaded, [_NOTES])
        self.assertEqual(await self.storage.list_keys(), [])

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
        self.assertEqual(self.files(), ["chat/alice/.20261219T190000Z.md.partial", _DIGEST])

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
    async def test_does_not_restore_a_file_deleted_on_purpose(self) -> None:
        await self.store(_NOTES, b"2026-12-01 10:00 likes tea\n")
        await self.store(_SEGMENT, b"one\n")
        self.write(_NOTES, b"2026-12-01 10:00 likes tea\n")
        self.delete_on_purpose(_NOTES)
        await self.service().restore_missing_files()
        self.assertFalse((self.data / _NOTES).exists())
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
        self.assertEqual(self.files(), [_SEGMENT, _DIGEST])

    async def test_a_restored_file_is_not_uploaded_again(self) -> None:
        await self.store(_SEGMENT, b"one\n")
        service = self.service()
        await service.restore_missing_files()
        await service.upload_changed_files()
        self.assertEqual(self.uploaded, [])

    async def test_keys_that_are_not_keys_of_files_in_the_state_are_not_restored(self) -> None:
        listed = ["../outside.jsonl", "chat/.hidden/a.jsonl"]
        download = AsyncMock()
        with (
            patch.object(ObjectStorage, "list_keys", AsyncMock(return_value=listed)),
            patch.object(ObjectStorage, "download_file", download),
        ):
            await self.service().restore_missing_files()
        download.assert_not_awaited()
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["backup-manifest.json"])
        self.assertEqual(self.files(), [])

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
        self.assertEqual(self.files(), [_ANSWERS, _SEGMENT])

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
        self.assertEqual(self.files(), [])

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
