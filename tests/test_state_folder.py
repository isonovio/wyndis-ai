import tempfile
import threading
import time
import unittest
from pathlib import Path

from wyndis_ai.state.folder import State

_VIEWER = "notes/viewers/viewer_one-1001.md"
_NOT_PATHS = ("", "/etc/hosts", "../outside.md", "notes/../../outside.md", "notes//a.md", "notes/", ".state.lock")
_DOT_PATHS = (".deleted/notes/a.md", "notes/.a.md.partial", "notes/.hidden/a.md", "notes/.")


class StateTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "state"
        self.state = State(self.root)

    def write(self, path: str, content: bytes = b"x") -> Path:
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        return file

    def test_a_path_is_made_of_plain_names_inside_the_state(self) -> None:
        self.assertEqual(self.state.file_of(_VIEWER), self.root / _VIEWER)
        self.assertEqual(self.state.path_of(self.root / _VIEWER), _VIEWER)
        for path in (*_NOT_PATHS, *_DOT_PATHS):
            with self.subTest(path):
                self.assertFalse(self.state.is_valid_path(path))
                with self.assertRaises(ValueError):
                    self.state.file_of(path)

    def test_its_paths_are_its_files_without_its_own_dot_files(self) -> None:
        self.write(_VIEWER)
        self.write("chat/alice/digest.md")
        self.write("notes/viewers/.viewer_two-1002.md.partial")
        with self.state.lock():
            self.state.delete("chat/alice/digest.md")
        self.write("chat/alice/digest.md")
        self.assertEqual(self.state.paths(), ["chat/alice/digest.md", _VIEWER])

    def test_a_state_that_does_not_exist_has_no_paths(self) -> None:
        self.assertEqual(self.state.paths(), [])

    def test_a_folder_names_its_files_relative_to_itself(self) -> None:
        folder = self.state.folder("notes/alice")
        self.assertEqual(folder.root, self.root / "notes/alice")
        self.assertEqual(folder.file("topics/schedule.md"), self.root / "notes/alice/topics/schedule.md")
        for name in ("../bob/topics/schedule.md", "/etc/hosts", "topics/.schedule.md", ""):
            with self.subTest(name), self.assertRaises(ValueError):
                folder.file(name)
        with self.assertRaises(ValueError):
            self.state.folder("../elsewhere")

    def test_the_lock_waits_while_another_holder_has_it(self) -> None:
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
        with self.state.lock():
            events.append("taken")
        holder.join()
        self.assertEqual(events, ["held", "let go", "taken"])

    def test_a_deletion_removes_the_file_and_is_recorded_until_it_is_forgotten(self) -> None:
        file = self.write(_VIEWER)
        self.state.delete(_VIEWER)
        self.assertFalse(file.exists())
        self.assertEqual(self.state.deleted_paths(), [_VIEWER])
        self.state.forget_deletion(_VIEWER)
        self.assertEqual(self.state.deleted_paths(), [])
