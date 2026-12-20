import tempfile
import unittest
from pathlib import Path

from wyndis_ai.backup.files import FileState
from wyndis_ai.backup.manifest import Manifest, SyncedFile

_STATE = FileState(size=4, modified_ns=1_000)
_GROWN = FileState(size=8, modified_ns=2_000)


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "data" / ".backup-manifest.json"

    def test_a_manifest_that_was_never_saved_is_empty(self) -> None:
        self.assertEqual(Manifest.load(self.file).synced, {})

    def test_a_saved_manifest_loads_as_it_was(self) -> None:
        manifest = Manifest.load(self.file)
        manifest.record("chat/alice/a.jsonl", _STATE, '"etag-1"')
        manifest.record("chat/alice/a.md", _GROWN, None)
        manifest.save()
        expected = {"chat/alice/a.jsonl": SyncedFile(_STATE, '"etag-1"'), "chat/alice/a.md": SyncedFile(_GROWN, None)}
        self.assertEqual(Manifest.load(self.file).synced, expected)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_an_unreadable_manifest_loads_empty_with_a_warning(self) -> None:
        self.file.parent.mkdir()
        for content in (b"not json", b'{"a.jsonl": {"size": 4}}'):
            self.file.write_bytes(content)
            with self.subTest(content=content), self.assertLogs("wyndis_ai.backup.manifest", "WARNING") as logs:
                self.assertEqual(Manifest.load(self.file).synced, {})
            self.assertIn("every file will be uploaded again", logs.output[0])

    def test_unsynced_are_the_states_that_differ_from_what_was_recorded(self) -> None:
        manifest = Manifest.load(self.file)
        manifest.record("same.jsonl", _STATE, None)
        manifest.record("grown.jsonl", _STATE, None)
        states = {"same.jsonl": _STATE, "grown.jsonl": _GROWN, "new.jsonl": _STATE}
        self.assertEqual(manifest.unsynced(states), {"grown.jsonl": _GROWN, "new.jsonl": _STATE})

    def test_recording_a_key_again_replaces_what_was_recorded(self) -> None:
        manifest = Manifest.load(self.file)
        manifest.record("a.jsonl", _STATE, '"etag-1"')
        manifest.record("a.jsonl", _GROWN, '"etag-2"')
        self.assertEqual(manifest.synced, {"a.jsonl": SyncedFile(_GROWN, '"etag-2"')})

    def test_keep_only_forgets_every_other_key(self) -> None:
        manifest = Manifest.load(self.file)
        for key in ("kept.jsonl", "forgotten.jsonl"):
            manifest.record(key, _STATE, None)
        manifest.keep_only({"kept.jsonl", "never-recorded.jsonl"})
        self.assertEqual(list(manifest.synced), ["kept.jsonl"])
