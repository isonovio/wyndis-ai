import hashlib
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from wyndis_ai.state.folder import State
from wyndis_ai.state.merge import Changes, Merged, MergeError, fingerprint_of, merge, write_changes

_VIEWER = "notes/alice/viewers/viewer_one-1001.md"
_TOPIC = "notes/alice/topics/schedule.md"
_DIGEST = "chat/alice/digest.md"
_CHANGED_SINCE = "no longer as the changes found it, so nothing was merged"


class FingerprintTests(unittest.TestCase):
    def test_is_the_sha256_of_the_content_and_none_for_a_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "notes.md"
            self.assertIsNone(fingerprint_of(file))
            file.write_bytes(b"2026-12-01 10:00 likes tea\n")
            self.assertEqual(fingerprint_of(file), hashlib.sha256(b"2026-12-01 10:00 likes tea\n").hexdigest())


class MergeTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "state"
        self.changes_folder = Path(temp.name) / "changes"
        self.state = State(self.root)

    def write(self, path: str, content: bytes) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def fingerprints(self, *paths: str) -> dict[str, str | None]:
        return {path: fingerprint_of(self.root / path) for path in paths}

    def changes(self, fingerprints_before: dict[str, str | None], contents: dict[str, bytes]) -> Changes:
        self.changes_folder.mkdir()
        (self.changes_folder / "fingerprints.json").write_text(json.dumps(fingerprints_before), "utf-8")
        for path, content in contents.items():
            file = self.changes_folder / "files" / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        return Changes.read(self.changes_folder)

    def test_replaces_an_edited_file_and_creates_a_new_one(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        before = self.fingerprints(_VIEWER, _TOPIC)
        merged = merge(
            self.state, self.changes(before, {_VIEWER: b"2026-12-01 10:00 likes green tea\n", _TOPIC: b"x\n"})
        )
        self.assertEqual(merged, Merged(replaced=[_VIEWER], created=[_TOPIC], deleted=[]))
        self.assertEqual((self.root / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes green tea\n")
        self.assertEqual((self.root / _TOPIC).read_bytes(), b"x\n")

    def test_leaves_a_file_with_its_content_from_before_untouched(self) -> None:
        self.write(_DIGEST, b"digest\n")
        modified_before = (self.root / _DIGEST).stat().st_mtime_ns
        merged = merge(self.state, self.changes(self.fingerprints(_DIGEST), {_DIGEST: b"digest\n"}))
        self.assertEqual(merged, Merged(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.root / _DIGEST).stat().st_mtime_ns, modified_before)

    def test_a_file_left_as_it_was_may_have_changed_in_the_state_since(self) -> None:
        self.write(_DIGEST, b"digest\n")
        before = self.fingerprints(_DIGEST, _TOPIC)
        self.write(_DIGEST, b"digest\n\nwritten by the service\n")
        self.write(_TOPIC, b"written by the service\n")
        merged = merge(self.state, self.changes(before, {_DIGEST: b"digest\n"}))
        self.assertEqual(merged, Merged(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.root / _DIGEST).read_bytes(), b"digest\n\nwritten by the service\n")
        self.assertEqual((self.root / _TOPIC).read_bytes(), b"written by the service\n")

    def test_deletes_a_listed_file_without_content_and_records_the_deletion(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(_TOPIC, b"x\n")
        merged = merge(self.state, self.changes(self.fingerprints(_VIEWER), {}))
        self.assertEqual(merged, Merged(replaced=[], created=[], deleted=[_VIEWER]))
        self.assertFalse((self.root / _VIEWER).exists())
        self.assertTrue((self.root / _TOPIC).exists())
        self.assertEqual(self.state.deleted_paths(), [_VIEWER])

    def test_refuses_every_change_when_a_file_it_changes_changed_since(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(_TOPIC, b"x\n")
        before = self.fingerprints(_VIEWER, _TOPIC)
        (self.root / _TOPIC).write_bytes(b"x\n2026-12-02 12:00 y\n")
        changes = self.changes(before, {_VIEWER: b"edited\n", _TOPIC: b"edited\n"})
        with self.assertRaisesRegex(MergeError, f"{_CHANGED_SINCE}: {_TOPIC}$"):
            merge(self.state, changes)
        self.assertEqual((self.root / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes tea\n")

    def test_refuses_to_create_a_file_that_appeared_since(self) -> None:
        before = self.fingerprints(_TOPIC)
        self.write(_TOPIC, b"written by the service\n")
        with self.assertRaisesRegex(MergeError, f"{_CHANGED_SINCE}: {_TOPIC}$"):
            merge(self.state, self.changes(before, {_TOPIC: b"written by hand\n"}))
        self.assertEqual((self.root / _TOPIC).read_bytes(), b"written by the service\n")

    def test_takes_any_path_whatever_the_name_or_content_of_its_file(self) -> None:
        segment, badly_named = "chat/alice/segments/20261219T190000Z.jsonl", "notes/alice/topics/Schedule.md"
        before = self.fingerprints(segment, badly_named, _VIEWER)
        merged = merge(self.state, self.changes(before, {segment: b"{", badly_named: b"x\n", _VIEWER: b"\xff"}))
        self.assertEqual(merged, Merged(replaced=[], created=[segment, badly_named, _VIEWER], deleted=[]))
        self.assertEqual((self.root / _VIEWER).read_bytes(), b"\xff")

    def test_refuses_what_is_not_a_path_of_a_file_in_the_state(self) -> None:
        refused = [
            "",
            "/etc/hosts",
            ".state.lock",
            ".deleted/notes/alice/topics/schedule.md",
            "notes//topics/schedule.md",
            "notes/alice/viewers/../../../config.toml",
        ]
        for path in refused:
            with self.subTest(path):
                changes = Changes(self.changes_folder, {path: None, _TOPIC: None})
                with self.assertRaisesRegex(MergeError, "^not a path of a file in the state, so nothing was merged: "):
                    merge(self.state, changes)
        self.assertFalse(self.root.exists())

    def test_waits_while_another_holder_has_the_lock(self) -> None:
        changes = self.changes(self.fingerprints(_TOPIC), {_TOPIC: b"x\n"})
        events: list[str] = []

        def hold_for_a_while() -> None:
            with self.state.lock():
                events.append("held")
                time.sleep(0.3)
                events.append("let go")

        holder = threading.Thread(target=hold_for_a_while)
        holder.start()
        while not events:
            time.sleep(0.01)
        merge(self.state, changes)
        events.append("merged")
        holder.join()
        self.assertEqual(events, ["held", "let go", "merged"])
        self.assertEqual((self.root / _TOPIC).read_bytes(), b"x\n")


class ChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_reads_the_fingerprints_from_before_and_the_content_of_each_path(self) -> None:
        (self.folder / "fingerprints.json").write_text(f'{{"{_TOPIC}": null, "{_VIEWER}": "abc"}}', "utf-8")
        (self.folder / "files" / _TOPIC).parent.mkdir(parents=True)
        (self.folder / "files" / _TOPIC).write_bytes(b"x\n")
        changes = Changes.read(self.folder)
        self.assertEqual(changes.fingerprints_before, {_TOPIC: None, _VIEWER: "abc"})
        self.assertEqual((changes.content_of(_TOPIC), changes.content_of(_VIEWER)), (b"x\n", None))

    def test_refuses_a_file_that_the_fingerprints_do_not_list(self) -> None:
        (self.folder / "fingerprints.json").write_text("{}", "utf-8")
        (self.folder / "files" / _TOPIC).parent.mkdir(parents=True)
        (self.folder / "files" / _TOPIC).write_bytes(b"x\n")
        with self.assertRaisesRegex(MergeError, f"not in fingerprints.json, so nothing was merged: {_TOPIC}$"):
            Changes.read(self.folder)

    def test_refuses_fingerprints_that_are_not_a_map_of_paths_to_fingerprints(self) -> None:
        (self.folder / "fingerprints.json").write_text('["abc"]', "utf-8")
        with self.assertRaisesRegex(MergeError, "^fingerprints.json: "):
            Changes.read(self.folder)


class WriteChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.before = folder / "before"
        self.after = folder / "after"
        self.changes_folder = folder / "changes"

    def write(self, root: Path, path: str, content: bytes) -> None:
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def test_lists_only_the_paths_whose_files_differ(self) -> None:
        maps = "notes/alice/topics/maps.md"
        for root in (self.before, self.after):
            self.write(root, _DIGEST, b"2026-12-01 20:00 to 23:00\nplayed ranked\n")
        self.write(self.before, _VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(self.after, _VIEWER, b"2026-12-01 10:00 likes green tea\n")
        self.write(self.before, _TOPIC, b"2026-12-01 10:00 streams on Sundays\n")
        self.write(self.after, maps, b"2026-12-01 10:00 plays Mirage\n")
        write_changes(self.before, self.after, self.changes_folder)
        changes = Changes.read(self.changes_folder)
        expected = {
            maps: None,
            _TOPIC: fingerprint_of(self.before / _TOPIC),
            _VIEWER: fingerprint_of(self.before / _VIEWER),
        }
        self.assertEqual(changes.fingerprints_before, expected)
        contents = [changes.content_of(path) for path in (maps, _TOPIC, _VIEWER)]
        self.assertEqual(contents, [b"2026-12-01 10:00 plays Mirage\n", None, b"2026-12-01 10:00 likes green tea\n"])

    def test_merged_into_the_state_at_before_they_give_the_files_at_after(self) -> None:
        self.write(self.before, _VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(self.before, _TOPIC, b"2026-12-01 10:00 streams on Sundays\n")
        self.write(self.after, _VIEWER, b"2026-12-01 10:00 likes green tea\n")
        self.write(self.after, _DIGEST, b"2026-12-01 20:00 to 23:00\nplayed ranked\n")
        write_changes(self.before, self.after, self.changes_folder)
        state = State(self.before)
        merge(state, Changes.read(self.changes_folder))
        after = State(self.after)
        self.assertEqual(state.paths(), after.paths())
        for path in after.paths():
            self.assertEqual(state.file_of(path).read_bytes(), after.file_of(path).read_bytes())

    def test_leaves_out_dot_files_on_either_side(self) -> None:
        self.write(self.before, ".DS_Store", b"x")
        self.write(self.after, "notes/.DS_Store", b"y")
        self.write(self.after, ".git/HEAD", b"ref: refs/heads/main\n")
        write_changes(self.before, self.after, self.changes_folder)
        self.assertEqual(Changes.read(self.changes_folder).fingerprints_before, {})
        self.assertFalse((self.changes_folder / "files").exists())

    def test_refuses_a_changes_folder_that_exists(self) -> None:
        self.changes_folder.mkdir()
        with self.assertRaises(FileExistsError):
            write_changes(self.before, self.after, self.changes_folder)
