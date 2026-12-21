import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.backup.files import FileState, belongs_in_backup, file_states
from wyndis_ai.state.partial_files import partial_file_for


class FileStateTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def write(self, key: str, content: bytes = b"one\n") -> Path:
        file = self.folder / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        return file

    def test_the_state_of_a_file_changes_when_it_grows(self) -> None:
        file = self.write("a.jsonl")
        before = FileState.of(file)
        self.assertEqual((before.size, before), (4, FileState.of(file)))
        with file.open("ab") as appended:
            appended.write(b"two\n")
        self.assertEqual(FileState.of(file).size, 8)
        self.assertNotEqual(FileState.of(file), before)

    def test_file_states_are_keyed_by_the_path_inside_the_folder(self) -> None:
        chat = self.write("chat/alice/20261219T190000Z.jsonl")
        answers = self.write("answers/2026-12-19.jsonl", b"")
        expected = {
            "chat/alice/20261219T190000Z.jsonl": FileState.of(chat),
            "answers/2026-12-19.jsonl": FileState.of(answers),
        }
        self.assertEqual(file_states(self.folder), expected)

    def test_file_states_leave_out_dot_files_and_everything_in_dot_folders(self) -> None:
        digest = self.write("chat/alice/20261219T190000Z.md")
        partial_file_for(digest).write_bytes(b"half")
        self.write(".backup-manifest.json")
        self.write(".cache/kept-out.jsonl")
        self.assertEqual(list(file_states(self.folder)), ["chat/alice/20261219T190000Z.md"])

    def test_a_folder_that_does_not_exist_has_no_files(self) -> None:
        self.assertEqual(file_states(self.folder / "missing"), {})


class BelongsInBackupTests(unittest.TestCase):
    def test_a_path_of_plain_names_belongs(self) -> None:
        for key in ("answers/2026-12-19.jsonl", "chat/alice/20261219T190000Z.jsonl", "notes"):
            with self.subTest(key=key):
                self.assertTrue(belongs_in_backup(key))

    def test_a_path_that_could_leave_the_folder_or_names_a_dot_file_does_not(self) -> None:
        keys = ("../outside.jsonl", "chat/../../outside.jsonl", "/etc/passwd", "chat//a.jsonl", "chat/", "")
        dot_files = (".backup-manifest.json", "chat/.hidden/a.jsonl", "chat/alice/.", "chat/alice/.a.md.partial")
        for key in (*keys, *dot_files):
            with self.subTest(key=key):
                self.assertFalse(belongs_in_backup(key))
