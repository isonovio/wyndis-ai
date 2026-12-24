import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.files import partial_file_for, read_text, write_in_one_rename


class FilesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_the_partial_file_is_a_dot_file_beside_the_file(self) -> None:
        self.assertEqual(partial_file_for(Path("chat/alice/a.md")), Path("chat/alice/.a.md.partial"))

    def test_writing_replaces_the_content_and_leaves_nothing_else_behind(self) -> None:
        file = self.folder / "a.md"
        write_in_one_rename(file, b"first")
        write_in_one_rename(file, b"second")
        self.assertEqual(file.read_bytes(), b"second")
        self.assertEqual(list(self.folder.iterdir()), [file])

    def test_writing_creates_the_folder(self) -> None:
        file = self.folder / "notes" / "alice" / "community.md"
        write_in_one_rename(file, b"2026-12-01 12:00 chat asks for Sunday streams\n")
        self.assertEqual(file.read_bytes(), b"2026-12-01 12:00 chat asks for Sunday streams\n")

    def test_reads_a_file_s_text_and_nothing_for_a_missing_file(self) -> None:
        file = self.folder / "notes.md"
        self.assertEqual(read_text(file), "")
        file.write_bytes("2026-12-01 12:00 says “gg”\n".encode())
        self.assertEqual(read_text(file), "2026-12-01 12:00 says “gg”\n")

    def test_reads_bytes_that_are_not_utf8_as_replacement_characters_with_a_warning(self) -> None:
        file = self.folder / "notes.md"
        file.write_bytes(b"likes t\xffa\n")
        with self.assertLogs("wyndis_ai.state.files", "WARNING") as logs:
            self.assertEqual(read_text(file), "likes t\ufffda\n")
        self.assertIn("notes.md", logs.output[0])
