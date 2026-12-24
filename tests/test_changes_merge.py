import tempfile
import threading
import time
import unittest
from pathlib import Path

from wyndis_ai.state.changes.comparison import Difference, fingerprint_of
from wyndis_ai.state.changes.format import Changes
from wyndis_ai.state.changes.merge import MergeError, merge
from wyndis_ai.state.folder import State

_VIEWER = "notes/alice/viewers/viewer_one-1001.md"
_COMMUNITY = "notes/alice/community.md"
_DIGEST = "chat/alice/digest.md"
_CHANGED_SINCE = "no longer as the changes found it, so nothing was merged"


class MergeTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "state"
        self.state = State(self.root)

    def write(self, path: str, content: bytes) -> None:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def fingerprints(self, *paths: str) -> dict[str, str | None]:
        return {path: fingerprint_of(self.root / path) for path in paths}

    def test_replaces_an_edited_file_and_creates_a_new_one(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        before = self.fingerprints(_VIEWER, _COMMUNITY)
        difference = merge(
            self.state, Changes(before, {_VIEWER: b"2026-12-01 10:00 likes green tea\n", _COMMUNITY: b"x\n"})
        )
        self.assertEqual(difference, Difference(replaced=[_VIEWER], created=[_COMMUNITY], deleted=[]))
        self.assertEqual((self.root / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes green tea\n")
        self.assertEqual((self.root / _COMMUNITY).read_bytes(), b"x\n")

    def test_leaves_a_file_with_its_content_from_before_untouched(self) -> None:
        self.write(_DIGEST, b"digest\n")
        modified_before = (self.root / _DIGEST).stat().st_mtime_ns
        difference = merge(self.state, Changes(self.fingerprints(_DIGEST), {_DIGEST: b"digest\n"}))
        self.assertEqual(difference, Difference(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.root / _DIGEST).stat().st_mtime_ns, modified_before)

    def test_a_file_left_as_it_was_may_have_changed_in_the_state_since(self) -> None:
        self.write(_DIGEST, b"digest\n")
        before = self.fingerprints(_DIGEST, _COMMUNITY)
        self.write(_DIGEST, b"digest\n\nwritten by the service\n")
        self.write(_COMMUNITY, b"written by the service\n")
        difference = merge(self.state, Changes(before, {_DIGEST: b"digest\n"}))
        self.assertEqual(difference, Difference(replaced=[], created=[], deleted=[]))
        self.assertEqual((self.root / _DIGEST).read_bytes(), b"digest\n\nwritten by the service\n")
        self.assertEqual((self.root / _COMMUNITY).read_bytes(), b"written by the service\n")

    def test_deletes_a_listed_file_without_content_and_records_the_deletion(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(_COMMUNITY, b"x\n")
        difference = merge(self.state, Changes(self.fingerprints(_VIEWER), {}))
        self.assertEqual(difference, Difference(replaced=[], created=[], deleted=[_VIEWER]))
        self.assertFalse((self.root / _VIEWER).exists())
        self.assertTrue((self.root / _COMMUNITY).exists())
        self.assertEqual(self.state.deleted_paths(), [_VIEWER])

    def test_refuses_every_change_when_a_file_it_changes_changed_since(self) -> None:
        self.write(_VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(_COMMUNITY, b"x\n")
        before = self.fingerprints(_VIEWER, _COMMUNITY)
        (self.root / _COMMUNITY).write_bytes(b"x\n2026-12-02 12:00 y\n")
        changes = Changes(before, {_VIEWER: b"edited\n", _COMMUNITY: b"edited\n"})
        with self.assertRaisesRegex(MergeError, f"{_CHANGED_SINCE}: {_COMMUNITY}$"):
            merge(self.state, changes)
        self.assertEqual((self.root / _VIEWER).read_bytes(), b"2026-12-01 10:00 likes tea\n")

    def test_refuses_to_create_a_file_that_appeared_since(self) -> None:
        before = self.fingerprints(_COMMUNITY)
        self.write(_COMMUNITY, b"written by the service\n")
        with self.assertRaisesRegex(MergeError, f"{_CHANGED_SINCE}: {_COMMUNITY}$"):
            merge(self.state, Changes(before, {_COMMUNITY: b"written by hand\n"}))
        self.assertEqual((self.root / _COMMUNITY).read_bytes(), b"written by the service\n")

    def test_takes_any_path_whatever_the_name_or_content_of_its_file(self) -> None:
        segment, badly_named = "chat/alice/segments/20261219T190000Z.jsonl", "notes/alice/viewers/Bob.md"
        before = self.fingerprints(segment, badly_named, _VIEWER)
        difference = merge(self.state, Changes(before, {segment: b"{", badly_named: b"x\n", _VIEWER: b"\xff"}))
        self.assertEqual(difference, Difference(replaced=[], created=[segment, badly_named, _VIEWER], deleted=[]))
        self.assertEqual((self.root / _VIEWER).read_bytes(), b"\xff")

    def test_refuses_what_is_not_a_path_of_a_file_in_the_state(self) -> None:
        refused = [
            "",
            "/etc/hosts",
            ".state.lock",
            ".deleted/notes/alice/community.md",
            "notes//community.md",
            "notes/alice/viewers/../../../config.toml",
        ]
        for path in refused:
            with self.subTest(path):
                changes = Changes({path: None, _COMMUNITY: None}, {})
                with self.assertRaisesRegex(MergeError, "^not a path of a file in the state, so nothing was merged: "):
                    merge(self.state, changes)
        self.assertFalse(self.root.exists())

    def test_waits_while_another_holder_has_the_lock(self) -> None:
        changes = Changes(self.fingerprints(_COMMUNITY), {_COMMUNITY: b"x\n"})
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
        self.assertEqual((self.root / _COMMUNITY).read_bytes(), b"x\n")
