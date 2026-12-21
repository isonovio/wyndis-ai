import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.partial_files import partial_file_for, write_in_one_rename


class PartialFilesTests(unittest.TestCase):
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
