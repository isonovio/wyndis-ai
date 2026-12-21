import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.backup.manifest import FileState, Manifest

_STATE = FileState(size=4, modified_ns=1_000)
_GROWN = FileState(size=8, modified_ns=2_000)


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "data" / "backup-manifest.json"

    def test_a_manifest_that_was_never_saved_is_empty(self) -> None:
        self.assertEqual(Manifest.load(self.file).synced, {})

    def test_knows_whether_it_has_been_saved_even_when_it_is_unreadable(self) -> None:
        manifest = Manifest.load(self.file)
        self.assertFalse(manifest.has_been_saved())
        manifest.save()
        self.assertTrue(Manifest.load(self.file).has_been_saved())
        self.file.write_text("not json", "utf-8")
        with self.assertLogs("wyndis_ai.state.backup.manifest", "WARNING"):
            self.assertTrue(Manifest.load(self.file).has_been_saved())

    def test_a_saved_manifest_loads_as_it_was(self) -> None:
        manifest = Manifest.load(self.file)
        manifest.record("chat/alice/a.jsonl", _STATE)
        manifest.record("chat/alice/a.md", _GROWN)
        manifest.save()
        self.assertEqual(Manifest.load(self.file).synced, {"chat/alice/a.jsonl": _STATE, "chat/alice/a.md": _GROWN})
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_an_unreadable_manifest_loads_empty_with_a_warning(self) -> None:
        self.file.parent.mkdir()
        for content in (b"not json", b'{"a.jsonl": {"size": 4}}'):
            self.file.write_bytes(content)
            with self.subTest(content=content), self.assertLogs("wyndis_ai.state.backup.manifest", "WARNING") as logs:
                self.assertEqual(Manifest.load(self.file).synced, {})
            self.assertIn("every file will be uploaded again", logs.output[0])

    def test_unsynced_are_the_states_that_differ_from_what_was_recorded(self) -> None:
        manifest = Manifest.load(self.file)
        manifest.record("same.jsonl", _STATE)
        manifest.record("grown.jsonl", _STATE)
        states = {"same.jsonl": _STATE, "grown.jsonl": _GROWN, "new.jsonl": _STATE}
        self.assertEqual(manifest.unsynced(states), {"grown.jsonl": _GROWN, "new.jsonl": _STATE})

    def test_recording_a_key_again_replaces_what_was_recorded(self) -> None:
        manifest = Manifest.load(self.file)
        manifest.record("a.jsonl", _STATE)
        manifest.record("a.jsonl", _GROWN)
        self.assertEqual(manifest.synced, {"a.jsonl": _GROWN})

    def test_keep_only_forgets_every_other_key(self) -> None:
        manifest = Manifest.load(self.file)
        for key in ("kept.jsonl", "forgotten.jsonl"):
            manifest.record(key, _STATE)
        manifest.keep_only({"kept.jsonl", "never-recorded.jsonl"})
        self.assertEqual(list(manifest.synced), ["kept.jsonl"])


class FileStateTests(unittest.TestCase):
    def test_the_state_of_a_file_changes_when_it_grows(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "a.jsonl"
            file.write_bytes(b"one\n")
            before = FileState.of(file)
            self.assertEqual((before.size, before), (4, FileState.of(file)))
            with file.open("ab") as appended:
                appended.write(b"two\n")
            self.assertEqual(FileState.of(file).size, 8)
            self.assertNotEqual(FileState.of(file), before)
