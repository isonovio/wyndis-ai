import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.backup.manifest import FileStamp, Manifest

_STAMP = FileStamp(size=4, modified_ns=1_000)
_GROWN = FileStamp(size=8, modified_ns=2_000)


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.location = Path(temp.name) / "data" / "backup-manifest.json"

    def test_a_manifest_that_was_never_saved_is_empty(self) -> None:
        self.assertEqual(Manifest.load(self.location).stamps, {})

    def test_knows_whether_it_has_been_saved_even_when_it_is_unreadable(self) -> None:
        manifest = Manifest.load(self.location)
        self.assertFalse(manifest.has_been_saved())
        manifest.save()
        self.assertTrue(Manifest.load(self.location).has_been_saved())
        self.location.write_text("not json", "utf-8")
        with self.assertLogs("wyndis_ai.state.backup.manifest", "WARNING"):
            self.assertTrue(Manifest.load(self.location).has_been_saved())

    def test_a_saved_manifest_loads_as_it_was(self) -> None:
        manifest = Manifest.load(self.location)
        manifest.record("chat/alice/a.jsonl", _STAMP)
        manifest.record("chat/alice/a.md", _GROWN)
        manifest.save()
        self.assertEqual(Manifest.load(self.location).stamps, {"chat/alice/a.jsonl": _STAMP, "chat/alice/a.md": _GROWN})
        self.assertEqual(list(self.location.parent.iterdir()), [self.location])

    def test_an_unreadable_manifest_loads_empty_with_a_warning(self) -> None:
        self.location.parent.mkdir()
        for content in (b"not json", b'{"a.jsonl": {"size": 4}}'):
            self.location.write_bytes(content)
            with self.subTest(content=content), self.assertLogs("wyndis_ai.state.backup.manifest", "WARNING") as logs:
                self.assertEqual(Manifest.load(self.location).stamps, {})
            self.assertIn("every file will be uploaded again", logs.output[0])

    def test_unsynced_are_the_stamps_that_differ_from_what_was_recorded(self) -> None:
        manifest = Manifest.load(self.location)
        manifest.record("same.jsonl", _STAMP)
        manifest.record("grown.jsonl", _STAMP)
        stamps = {"same.jsonl": _STAMP, "grown.jsonl": _GROWN, "new.jsonl": _STAMP}
        self.assertEqual(manifest.unsynced(stamps), {"grown.jsonl": _GROWN, "new.jsonl": _STAMP})

    def test_recording_a_path_again_replaces_what_was_recorded(self) -> None:
        manifest = Manifest.load(self.location)
        manifest.record("a.jsonl", _STAMP)
        manifest.record("a.jsonl", _GROWN)
        self.assertEqual(manifest.stamps, {"a.jsonl": _GROWN})

    def test_keep_only_forgets_every_other_path(self) -> None:
        manifest = Manifest.load(self.location)
        for path in ("kept.jsonl", "forgotten.jsonl"):
            manifest.record(path, _STAMP)
        manifest.keep_only({"kept.jsonl", "never-recorded.jsonl"})
        self.assertEqual(list(manifest.stamps), ["kept.jsonl"])


class FileStampTests(unittest.TestCase):
    def test_the_stamp_of_a_file_changes_when_it_grows(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.jsonl"
            file.write_bytes(b"one\n")
            before = FileStamp.of(file)
            self.assertEqual((before.size, before), (4, FileStamp.of(file)))
            with file.open("ab") as appended:
                appended.write(b"two\n")
            self.assertEqual(FileStamp.of(file).size, 8)
            self.assertNotEqual(FileStamp.of(file), before)
