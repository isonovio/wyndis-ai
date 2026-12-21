import asyncio
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import obstore
from obstore.store import MemoryStore

from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.memory_lock import MemoryLock
from wyndis_ai.memory_review import (
    ImportedPush,
    MemoryFiles,
    MemoryImporter,
    ReviewPush,
    ReviewPushError,
    fingerprint_of,
)

_VIEWER = "notes/alice/viewers/viewer_one-1001.md"
_TOPIC = "notes/alice/topics/schedule.md"
_DIGEST = "chat/alice/digest.md"


class FingerprintTests(unittest.TestCase):
    def test_is_the_sha256_of_the_content_and_none_for_a_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "notes.md"
            self.assertIsNone(fingerprint_of(file))
            file.write_bytes(b"2026-12-01 10:00 likes tea\n")
            self.assertEqual(fingerprint_of(file), hashlib.sha256(b"2026-12-01 10:00 likes tea\n").hexdigest())


class MemoryImporterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.data = root / "data"
        self.push_folder = root / "push"
        self.memory_lock = MemoryLock(self.data / ".memory.lock")
        self.bucket = MemoryStore()
        self.memory_files = MemoryFiles(
            data_folder=self.data,
            digest_files=frozenset({self.data / _DIGEST, self.data / "speech/alice/digest.md"}),
            notes_folders=frozenset({self.data / "notes/alice"}),
        )

    def importer(self, with_a_bucket: bool = True) -> MemoryImporter:
        storage = ObjectStorage(self.bucket) if with_a_bucket else None
        return MemoryImporter(self.memory_files, self.memory_lock, storage)

    async def write(self, key: str, content: bytes) -> None:
        """A file on disk that the backup has uploaded."""
        file = self.data / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        await obstore.put_async(self.bucket, key, content)

    def pulled(self, *keys: str) -> dict[str, str | None]:
        return {key: fingerprint_of(self.data / key) for key in keys}

    def push(self, pulled: dict[str, str | None], contents: dict[str, bytes]) -> ReviewPush:
        self.push_folder.mkdir()
        (self.push_folder / "fingerprints.json").write_text(json.dumps(pulled), "utf-8")
        for key, content in contents.items():
            file = self.push_folder / "files" / key
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        return ReviewPush.read(self.push_folder)

    async def stored_keys(self) -> list[str]:
        return sorted(await ObjectStorage(self.bucket).list_keys())

    async def test_replaces_an_edited_file_and_creates_a_new_one(self) -> None:
        await self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        push = self.push(self.pulled(_VIEWER, _TOPIC), {_VIEWER: b"2026-12-01 10:00 likes green tea\n", _TOPIC: b"x\n"})
        imported = await self.importer().import_push(push)
        self.assertEqual(imported, ImportedPush(replaced=[_VIEWER], created=[_TOPIC], deleted=[]))
        self.assertEqual((self.data / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes green tea\n")
        self.assertEqual((self.data / _TOPIC).read_bytes(), b"x\n")

    async def test_leaves_a_file_pushed_as_it_was_pulled_untouched(self) -> None:
        await self.write(_DIGEST, b"digest\n")
        modified_before = (self.data / _DIGEST).stat().st_mtime_ns
        imported = await self.importer().import_push(self.push(self.pulled(_DIGEST), {_DIGEST: b"digest\n"}))
        self.assertEqual(imported, ImportedPush(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.data / _DIGEST).stat().st_mtime_ns, modified_before)

    async def test_deletes_a_file_left_out_of_the_push_on_disk_and_in_the_bucket(self) -> None:
        await self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        await self.write(_TOPIC, b"x\n")
        imported = await self.importer().import_push(self.push(self.pulled(_VIEWER), {}))
        self.assertEqual(imported, ImportedPush(replaced=[], created=[], deleted=[_VIEWER]))
        self.assertFalse((self.data / _VIEWER).exists())
        self.assertEqual(await self.stored_keys(), [_TOPIC])

    async def test_without_a_bucket_it_deletes_on_disk_only(self) -> None:
        await self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        await self.importer(with_a_bucket=False).import_push(self.push(self.pulled(_VIEWER), {}))
        self.assertFalse((self.data / _VIEWER).exists())
        self.assertEqual(await self.stored_keys(), [_VIEWER])

    async def test_refuses_the_whole_push_when_a_file_changed_here_since_the_pull(self) -> None:
        await self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        await self.write(_TOPIC, b"x\n")
        pulled = self.pulled(_VIEWER, _TOPIC)
        (self.data / _TOPIC).write_bytes(b"x\n2026-12-02 12:00 y\n")
        push = self.push(pulled, {_VIEWER: b"edited\n", _TOPIC: b"edited\n"})
        with self.assertRaisesRegex(
            ReviewPushError, f"changed here since the pull, so nothing was imported: {_TOPIC}$"
        ):
            await self.importer().import_push(push)
        self.assertEqual((self.data / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes tea\n")

    async def test_refuses_a_file_created_here_since_the_pull(self) -> None:
        pulled = self.pulled(_TOPIC)
        await self.write(_TOPIC, b"written by the service\n")
        with self.assertRaisesRegex(ReviewPushError, _TOPIC):
            await self.importer().import_push(self.push(pulled, {_TOPIC: b"written by hand\n"}))
        self.assertEqual((self.data / _TOPIC).read_bytes(), b"written by the service\n")

    async def test_refuses_a_key_that_is_not_a_digest_or_notes_file(self) -> None:
        refused = [
            ".backup-manifest.json",
            "chat/alice/20261219T190000Z.jsonl",
            "chat/bob/digest.md",
            "notes/alice/topics/Schedule.md",
            "notes/alice/viewers/viewer_one.md",
            "notes/alice/viewers/../../../config.toml",
            "notes/bob/topics/schedule.md",
        ]
        for key in refused:
            with self.subTest(key):
                push = ReviewPush(self.push_folder, {key: None, _TOPIC: None})
                with self.assertRaisesRegex(ReviewPushError, "^not a digest or notes file, so nothing was imported: "):
                    await self.importer().import_push(push)
        self.assertFalse(self.data.exists())

    async def test_refuses_content_that_is_not_utf8_text(self) -> None:
        push = self.push(self.pulled(_TOPIC, _VIEWER), {_TOPIC: b"x\n", _VIEWER: b"\xff\xfe"})
        with self.assertRaisesRegex(ReviewPushError, f"not UTF-8 text, so nothing was imported: {_VIEWER}$"):
            await self.importer().import_push(push)
        self.assertFalse((self.data / _TOPIC).exists())

    async def test_imports_only_once_nobody_else_holds_the_memory_lock(self) -> None:
        push = self.push(self.pulled(_TOPIC), {_TOPIC: b"x\n"})
        async with self.memory_lock.held():
            importing = asyncio.create_task(self.importer().import_push(push))
            await asyncio.sleep(0.3)
            self.assertFalse((self.data / _TOPIC).exists())
        await importing
        self.assertEqual((self.data / _TOPIC).read_bytes(), b"x\n")


class ReviewPushTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_reads_the_pulled_fingerprints_and_the_content_of_each_key(self) -> None:
        (self.folder / "fingerprints.json").write_text(f'{{"{_TOPIC}": null, "{_VIEWER}": "abc"}}', "utf-8")
        (self.folder / "files" / _TOPIC).parent.mkdir(parents=True)
        (self.folder / "files" / _TOPIC).write_bytes(b"x\n")
        push = ReviewPush.read(self.folder)
        self.assertEqual(push.pulled_fingerprints, {_TOPIC: None, _VIEWER: "abc"})
        self.assertEqual((push.content_of(_TOPIC), push.content_of(_VIEWER)), (b"x\n", None))

    def test_refuses_a_file_that_the_fingerprints_do_not_list(self) -> None:
        (self.folder / "fingerprints.json").write_text("{}", "utf-8")
        (self.folder / "files" / _TOPIC).parent.mkdir(parents=True)
        (self.folder / "files" / _TOPIC).write_bytes(b"x\n")
        with self.assertRaisesRegex(ReviewPushError, f"not in fingerprints.json, so nothing was imported: {_TOPIC}$"):
            ReviewPush.read(self.folder)

    def test_refuses_fingerprints_that_are_not_a_map_of_keys_to_fingerprints(self) -> None:
        (self.folder / "fingerprints.json").write_text('["abc"]', "utf-8")
        with self.assertRaisesRegex(ReviewPushError, "^fingerprints.json: "):
            ReviewPush.read(self.folder)
