import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from obstore.store import MemoryStore, S3Store

from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError

_ENVIRONMENT = {
    "BUCKET_NAME": "test-bucket",
    "AWS_ENDPOINT_URL_S3": "https://storage.example",
    "AWS_ACCESS_KEY_ID": "test-key-id",
    "AWS_SECRET_ACCESS_KEY": "test-secret",
}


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


class ObjectStorageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.storage = ObjectStorage(MemoryStore())

    def file_with(self, content: bytes) -> Path:
        file = self.folder / "local.jsonl"
        file.write_bytes(content)
        return file

    async def test_an_uploaded_file_is_listed_with_the_etag_the_upload_returned(self) -> None:
        uploaded = await self.storage.upload_file(self.file_with(b"one\n"), "chat/alice/a.jsonl")
        self.assertEqual(uploaded.key, "chat/alice/a.jsonl")
        self.assertIsNotNone(uploaded.etag)
        self.assertEqual(await self.storage.list_objects(), [uploaded])

    async def test_lists_every_object_in_every_folder(self) -> None:
        keys = [f"chat/alice/{number:03}.jsonl" for number in range(120)] + ["answers/2026-12-19.jsonl"]
        for key in keys:
            await self.storage.upload_file(self.file_with(b"one\n"), key)
        self.assertEqual(sorted(listed.key for listed in await self.storage.list_objects()), sorted(keys))

    async def test_uploading_to_the_same_key_again_changes_the_etag(self) -> None:
        first = await self.storage.upload_file(self.file_with(b"one\n"), "a.jsonl")
        second = await self.storage.upload_file(self.file_with(b"one\ntwo\n"), "a.jsonl")
        self.assertNotEqual(first.etag, second.etag)
        self.assertEqual(await self.storage.list_objects(), [second])

    async def test_a_downloaded_file_has_the_uploaded_content_and_etag(self) -> None:
        uploaded = await self.storage.upload_file(self.file_with(b"one\ntwo\n"), "chat/alice/a.jsonl")
        target = self.folder / "downloaded.jsonl"
        target.write_bytes(b"something older and longer than the object\n")
        downloaded = await self.storage.download_file("chat/alice/a.jsonl", target)
        self.assertEqual(target.read_bytes(), b"one\ntwo\n")
        self.assertEqual(downloaded, uploaded)

    async def test_downloading_a_missing_object_is_raised(self) -> None:
        with self.assertRaisesRegex(ObjectStorageError, "chat/missing.jsonl"):
            await self.storage.download_file("chat/missing.jsonl", self.folder / "downloaded.jsonl")

    async def test_a_missing_local_file_is_not_an_object_storage_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            await self.storage.upload_file(self.folder / "missing.jsonl", "a.jsonl")
        with self.assertRaises(FileNotFoundError):
            await self.storage.download_file("a.jsonl", self.folder / "missing-folder/a.jsonl")

    async def test_every_failed_request_is_raised_with_a_one_line_message(self) -> None:
        storage = _storage_nothing_listens_to()
        requests = {
            "list": storage.list_objects(),
            "upload": storage.upload_file(self.file_with(b"one\n"), "a.jsonl"),
            "download": storage.download_file("a.jsonl", self.folder / "downloaded.jsonl"),
        }
        for name, request in requests.items():
            with self.subTest(request=name), self.assertRaises(ObjectStorageError) as raised:
                await request
            self.assertNotIn("\n", str(raised.exception))


class FromEnvironmentTests(unittest.TestCase):
    def test_builds_an_s3_store_from_the_variables_fly_sets(self) -> None:
        with patch.dict(os.environ, _ENVIRONMENT, clear=True):
            store = ObjectStorage.from_environment().store
        assert isinstance(store, S3Store)
        config = dict(store.config)
        expected = {
            "bucket": "test-bucket",
            "endpoint": "https://storage.example",
            "access_key_id": "test-key-id",
            "secret_access_key": "test-secret",
            "region": "auto",
        }
        self.assertEqual(config, expected)

    def test_names_the_variables_that_are_missing_or_empty(self) -> None:
        environment = {"BUCKET_NAME": "test-bucket", "AWS_ACCESS_KEY_ID": ""}
        message = "missing environment variables: AWS_ENDPOINT_URL_S3, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"
        with patch.dict(os.environ, environment, clear=True), self.assertRaisesRegex(ObjectStorageError, message):
            ObjectStorage.from_environment()
