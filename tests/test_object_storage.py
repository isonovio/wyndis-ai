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

    async def downloaded(self, key: str) -> bytes:
        target = self.folder / "downloaded.jsonl"
        await self.storage.download_file(key, target)
        return target.read_bytes()

    async def test_an_uploaded_file_is_listed_under_its_key_and_downloads_with_the_same_content(self) -> None:
        await self.storage.upload_file(self.file_with(b"one\ntwo\n"), "chat/alice/a.jsonl")
        self.assertEqual(await self.storage.list_keys(), ["chat/alice/a.jsonl"])
        self.assertEqual(await self.downloaded("chat/alice/a.jsonl"), b"one\ntwo\n")

    async def test_lists_every_key_in_every_folder(self) -> None:
        keys = [f"chat/alice/{number:03}.jsonl" for number in range(120)] + ["answers/2026-12-19.jsonl"]
        for key in keys:
            await self.storage.upload_file(self.file_with(b"one\n"), key)
        self.assertEqual(sorted(await self.storage.list_keys()), sorted(keys))

    async def test_uploading_to_the_same_key_again_replaces_the_object(self) -> None:
        await self.storage.upload_file(self.file_with(b"one\n"), "a.jsonl")
        await self.storage.upload_file(self.file_with(b"one\ntwo\n"), "a.jsonl")
        self.assertEqual(await self.storage.list_keys(), ["a.jsonl"])
        self.assertEqual(await self.downloaded("a.jsonl"), b"one\ntwo\n")

    async def test_a_deleted_object_is_no_longer_listed_and_deleting_it_again_is_no_error(self) -> None:
        await self.storage.upload_file(self.file_with(b"one\n"), "a.jsonl")
        await self.storage.upload_file(self.file_with(b"two\n"), "b.jsonl")
        await self.storage.delete("a.jsonl")
        await self.storage.delete("a.jsonl")
        self.assertEqual(await self.storage.list_keys(), ["b.jsonl"])

    async def test_downloading_replaces_what_the_file_held(self) -> None:
        await self.storage.upload_file(self.file_with(b"one\n"), "a.jsonl")
        (self.folder / "downloaded.jsonl").write_bytes(b"something older and longer than the object\n")
        self.assertEqual(await self.downloaded("a.jsonl"), b"one\n")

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
            "list": storage.list_keys(),
            "upload": storage.upload_file(self.file_with(b"one\n"), "a.jsonl"),
            "download": storage.download_file("a.jsonl", self.folder / "downloaded.jsonl"),
            "delete": storage.delete("a.jsonl"),
        }
        for name, request in requests.items():
            with self.subTest(request=name), self.assertRaises(ObjectStorageError) as raised:
                await request
            self.assertNotIn("\n", str(raised.exception))


class FromEnvironmentTests(unittest.TestCase):
    def test_builds_an_s3_store_at_the_bucket_s_own_host_from_the_environment(self) -> None:
        with patch.dict(os.environ, _ENVIRONMENT, clear=True):
            store = ObjectStorage.from_environment().store
        assert isinstance(store, S3Store)
        config = dict(store.config)
        expected = {
            "bucket": "test-bucket",
            "endpoint_url_s3": "https://test-bucket.storage.example",
            "virtual_hosted_style_request": "true",
            "access_key_id": "test-key-id",
            "secret_access_key": "test-secret",
            "region": "auto",
        }
        self.assertEqual(config, expected)

    def test_the_bucket_goes_in_front_of_the_host_and_the_rest_of_the_endpoint_is_kept(self) -> None:
        environment = _ENVIRONMENT | {"AWS_ENDPOINT_URL_S3": "http://localhost:5000/"}
        with patch.dict(os.environ, environment, clear=True):
            store = ObjectStorage.from_environment().store
        assert isinstance(store, S3Store)
        self.assertEqual(dict(store.config)["endpoint_url_s3"], "http://test-bucket.localhost:5000/")

    def test_names_the_variables_that_are_missing_or_empty(self) -> None:
        environment = {"BUCKET_NAME": "test-bucket", "AWS_ACCESS_KEY_ID": ""}
        message = "missing environment variables: AWS_ENDPOINT_URL_S3, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY"
        with patch.dict(os.environ, environment, clear=True), self.assertRaisesRegex(ValueError, message):
            ObjectStorage.from_environment()
