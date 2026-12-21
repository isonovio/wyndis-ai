import hashlib
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from wyndis_ai.state.folder import State
from wyndis_ai.state.review import ImportedPush, MemoryImporter, ReviewPush, ReviewPushError, fingerprint_of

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


class MemoryImporterTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.data = root / "data"
        self.push_folder = root / "push"
        self.state = State(self.data)

    def importer(self) -> MemoryImporter:
        return MemoryImporter(self.state)

    def write(self, key: str, content: bytes) -> None:
        file = self.data / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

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

    def test_replaces_an_edited_file_and_creates_a_new_one(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        push = self.push(self.pulled(_VIEWER, _TOPIC), {_VIEWER: b"2026-12-01 10:00 likes green tea\n", _TOPIC: b"x\n"})
        imported = self.importer().import_push(push)
        self.assertEqual(imported, ImportedPush(replaced=[_VIEWER], created=[_TOPIC], deleted=[]))
        self.assertEqual((self.data / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes green tea\n")
        self.assertEqual((self.data / _TOPIC).read_bytes(), b"x\n")

    def test_leaves_a_file_pushed_as_it_was_pulled_untouched(self) -> None:
        self.write(_DIGEST, b"digest\n")
        modified_before = (self.data / _DIGEST).stat().st_mtime_ns
        imported = self.importer().import_push(self.push(self.pulled(_DIGEST), {_DIGEST: b"digest\n"}))
        self.assertEqual(imported, ImportedPush(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.data / _DIGEST).stat().st_mtime_ns, modified_before)

    def test_a_file_pushed_as_it_was_pulled_may_have_changed_here_since(self) -> None:
        self.write(_DIGEST, b"digest\n")
        pulled = self.pulled(_DIGEST, _TOPIC)
        self.write(_DIGEST, b"digest\n\nwritten by the service\n")
        self.write(_TOPIC, b"written by the service\n")
        imported = self.importer().import_push(self.push(pulled, {_DIGEST: b"digest\n"}))
        self.assertEqual(imported, ImportedPush(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.data / _DIGEST).read_bytes(), b"digest\n\nwritten by the service\n")
        self.assertEqual((self.data / _TOPIC).read_bytes(), b"written by the service\n")

    def test_deletes_a_pulled_file_left_out_of_the_push_and_marks_it_deleted_for_the_backup(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(_TOPIC, b"x\n")
        imported = self.importer().import_push(self.push(self.pulled(_VIEWER), {}))
        self.assertEqual(imported, ImportedPush(replaced=[], created=[], deleted=[_VIEWER]))
        self.assertFalse((self.data / _VIEWER).exists())
        self.assertTrue((self.data / _TOPIC).exists())
        self.assertEqual(self.state.deleted_keys(), [_VIEWER])

    def test_refuses_the_whole_push_when_a_file_changed_here_since_the_pull(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(_TOPIC, b"x\n")
        pulled = self.pulled(_VIEWER, _TOPIC)
        (self.data / _TOPIC).write_bytes(b"x\n2026-12-02 12:00 y\n")
        push = self.push(pulled, {_VIEWER: b"edited\n", _TOPIC: b"edited\n"})
        with self.assertRaisesRegex(
            ReviewPushError, f"changed here since the pull, so nothing was imported: {_TOPIC}$"
        ):
            self.importer().import_push(push)
        self.assertEqual((self.data / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes tea\n")

    def test_refuses_a_file_created_here_since_the_pull(self) -> None:
        pulled = self.pulled(_TOPIC)
        self.write(_TOPIC, b"written by the service\n")
        with self.assertRaisesRegex(ReviewPushError, _TOPIC):
            self.importer().import_push(self.push(pulled, {_TOPIC: b"written by hand\n"}))
        self.assertEqual((self.data / _TOPIC).read_bytes(), b"written by the service\n")

    def test_takes_any_file_the_backup_keeps_whatever_its_name_or_content(self) -> None:
        segment, badly_named = "chat/alice/segments/20261219T190000Z.jsonl", "notes/alice/topics/Schedule.md"
        push = self.push(
            self.pulled(segment, badly_named, _VIEWER), {segment: b"{", badly_named: b"x\n", _VIEWER: b"\xff"}
        )
        imported = self.importer().import_push(push)
        self.assertEqual(imported, ImportedPush(replaced=[], created=[segment, badly_named, _VIEWER], deleted=[]))
        self.assertEqual((self.data / _VIEWER).read_bytes(), b"\xff")

    def test_refuses_a_key_for_a_file_the_backup_leaves_out(self) -> None:
        refused = [
            "",
            "/etc/hosts",
            ".backup-manifest.json",
            ".state.lock",
            ".deleted/notes/alice/topics/schedule.md",
            "notes//topics/schedule.md",
            "notes/alice/viewers/../../../config.toml",
        ]
        for key in refused:
            with self.subTest(key):
                push = ReviewPush(self.push_folder, {key: None, _TOPIC: None})
                with self.assertRaisesRegex(ReviewPushError, "^not a file the backup keeps, so nothing was imported: "):
                    self.importer().import_push(push)
        self.assertFalse(self.data.exists())

    def test_waits_while_another_holder_has_the_lock(self) -> None:
        push = self.push(self.pulled(_TOPIC), {_TOPIC: b"x\n"})
        events: list[str] = []

        def hold_for_a_while() -> None:
            with self.state.batch():
                events.append("held")
                time.sleep(0.3)
                events.append("let go")

        holder = threading.Thread(target=hold_for_a_while)
        holder.start()
        while not events:
            time.sleep(0.01)
        self.importer().import_push(push)
        events.append("imported")
        holder.join()
        self.assertEqual(events, ["held", "let go", "imported"])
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
