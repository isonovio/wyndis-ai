import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from obstore.store import MemoryStore, S3Store

from wyndis_ai.backup.manifest import Manifest
from wyndis_ai.backup.service import BackupService
from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError, StoredObject
from wyndis_ai.partial_files import partial_file_for

_LOGGER = "wyndis_ai.backup.service"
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
        self.storage = ObjectStorage(MemoryStore())

    def service(self, storage: ObjectStorage | None = None, seconds_between_uploads: float = 60) -> BackupService:
        manifest = Manifest.load(self.data / ".backup-manifest.json")
        return BackupService(self.data, storage or self.storage, manifest, seconds_between_uploads)

    def write(self, key: str, content: bytes) -> Path:
        file = self.data / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        return file

    async def store(self, key: str, content: bytes) -> None:
        source = self.root / "source"
        source.write_bytes(content)
        await self.storage.upload_file(source, key)

    async def stored(self) -> dict[str, str | None]:
        return {stored.key: stored.etag for stored in await self.storage.list_objects()}

    async def stored_content(self, key: str) -> bytes:
        target = self.root / "downloaded"
        await self.storage.download_file(key, target)
        return target.read_bytes()

    def files(self) -> list[str]:
        return sorted(path.relative_to(self.data).as_posix() for path in self.data.rglob("*") if path.is_file())


class UploadTests(BackupServiceTests):
    async def test_uploads_every_file_under_its_path_in_the_data_folder(self) -> None:
        self.write(_SEGMENT, b"one\n")
        self.write(_ANSWERS, b"answer\n")
        await self.service().upload_changed_files()
        self.assertEqual(sorted(await self.stored()), [_ANSWERS, _SEGMENT])
        self.assertEqual(await self.stored_content(_SEGMENT), b"one\n")

    async def test_uploads_only_the_files_that_changed_since_the_last_upload(self) -> None:
        segment = self.write(_SEGMENT, b"one\n")
        self.write(_DIGEST, b"digest")
        service = self.service()
        await service.upload_changed_files()
        first = await self.stored()
        await service.upload_changed_files()
        self.assertEqual(await self.stored(), first)
        with segment.open("ab") as appended:
            appended.write(b"two\n")
        await service.upload_changed_files()
        second = await self.stored()
        self.assertEqual(await self.stored_content(_SEGMENT), b"one\ntwo\n")
        self.assertNotEqual(second[_SEGMENT], first[_SEGMENT])
        self.assertEqual(second[_DIGEST], first[_DIGEST])

    async def test_remembers_what_it_uploaded_when_started_again(self) -> None:
        self.write(_SEGMENT, b"one\n")
        await self.service().upload_changed_files()
        first = await self.stored()
        await self.service().upload_changed_files()
        self.assertEqual(await self.stored(), first)

    async def test_dot_files_are_not_uploaded(self) -> None:
        digest = self.write(_DIGEST, b"digest")
        partial_file_for(digest).write_bytes(b"half a digest")
        await self.service().upload_changed_files()
        self.assertEqual(list(await self.stored()), [_DIGEST])
        self.assertEqual(self.files(), [".backup-manifest.json", "chat/alice/.20261219T190000Z.md.partial", _DIGEST])

    async def test_a_failed_upload_is_logged_and_retried_while_the_others_go_through(self) -> None:
        self.write(_SEGMENT, b"one\n")
        self.write(_DIGEST, b"digest")
        upload = ObjectStorage.upload_file

        async def refuse_the_segment(storage: ObjectStorage, file: Path, key: str) -> StoredObject:
            if key == _SEGMENT:
                raise ObjectStorageError("refused")
            return await upload(storage, file, key)

        service = self.service()
        with patch.object(ObjectStorage, "upload_file", refuse_the_segment), self.assertLogs(_LOGGER) as logs:
            await service.upload_changed_files()
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{_SEGMENT}: upload failed and will be retried: refused"])
        self.assertEqual(list(await self.stored()), [_DIGEST])
        await service.upload_changed_files()
        self.assertEqual(sorted(await self.stored()), [_SEGMENT, _DIGEST])

    async def test_keeps_uploading_on_its_timer(self) -> None:
        task = asyncio.create_task(self.service(seconds_between_uploads=0.01).keep_uploading())
        self.write(_SEGMENT, b"one\n")
        async with asyncio.timeout(10):
            while _SEGMENT not in await self.stored():
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class RestoreTests(BackupServiceTests):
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
        stored = await self.stored()
        service = self.service()
        await service.restore_missing_files()
        await service.upload_changed_files()
        self.assertEqual(await self.stored(), stored)

    async def test_keys_that_do_not_belong_in_the_data_folder_are_not_restored(self) -> None:
        listed = [StoredObject("../outside.jsonl", None), StoredObject("chat/.hidden/a.jsonl", None)]
        download = AsyncMock()
        with (
            patch.object(ObjectStorage, "list_objects", AsyncMock(return_value=listed)),
            patch.object(ObjectStorage, "download_file", download),
        ):
            await self.service().restore_missing_files()
        download.assert_not_awaited()
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["data"])
        self.assertEqual(self.files(), [".backup-manifest.json"])

    async def test_a_failed_download_is_logged_and_leaves_no_file(self) -> None:
        await self.store(_SEGMENT, b"one\n")

        async def fail_halfway(storage: ObjectStorage, key: str, file: Path) -> StoredObject:
            file.write_bytes(b"on")
            raise ObjectStorageError("connection lost")

        service = self.service()
        with patch.object(ObjectStorage, "download_file", fail_halfway), self.assertLogs(_LOGGER) as logs:
            await service.restore_missing_files()
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{_SEGMENT}: not restored: connection lost"])
        self.assertEqual(self.files(), [".backup-manifest.json"])

    async def test_storage_that_cannot_be_reached_restores_nothing_and_does_not_raise(self) -> None:
        with self.assertLogs(_LOGGER, "ERROR") as logs:
            await self.service(_storage_nothing_listens_to()).restore_missing_files()
        self.assertIn("nothing restored: ", logs.output[0])
        self.assertFalse(self.data.exists())

    async def test_a_file_the_bucket_no_longer_has_is_uploaded_again_after_the_next_restore(self) -> None:
        self.write(_SEGMENT, b"one\n")
        await self.service().upload_changed_files()
        self.storage = ObjectStorage(MemoryStore())
        emptied = self.service()
        await emptied.upload_changed_files()
        self.assertEqual(await self.stored(), {})
        await emptied.restore_missing_files()
        await emptied.upload_changed_files()
        self.assertEqual(list(await self.stored()), [_SEGMENT])
