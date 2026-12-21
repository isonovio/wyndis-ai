import tempfile
import unittest
from pathlib import Path

from folders import folder_at
from wyndis_ai.state.web_mirror.store import WebMirror

_SUMMARY = "https://archive.example/summary.txt"
_SEARCH = "https://archive.example/a/../b.txt?year=2026"


class WebMirrorTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "mirror"
        self.mirror = WebMirror(folder_at(self.root))

    def test_a_page_that_was_never_saved_reads_as_empty(self) -> None:
        self.assertEqual(self.mirror.read(_SUMMARY), "")

    def test_reads_back_what_was_saved_without_the_blank_lines_around_it(self) -> None:
        self.mirror.save(_SUMMARY, "\nline one\nline two\n\n")
        self.assertEqual(self.mirror.read(_SUMMARY), "line one\nline two")

    def test_each_address_is_one_file_directly_in_the_folder(self) -> None:
        self.mirror.save(_SUMMARY, "summary")
        self.mirror.save(_SEARCH, "search")
        names = sorted(file.name for file in self.root.rglob("*"))
        expected = [
            "https%3A%2F%2Farchive.example%2Fa%2F..%2Fb.txt%3Fyear%3D2026",
            "https%3A%2F%2Farchive.example%2Fsummary.txt",
        ]
        self.assertEqual(names, expected)
        self.assertEqual((self.mirror.read(_SUMMARY), self.mirror.read(_SEARCH)), ("summary", "search"))

    def test_saving_again_replaces_the_text_and_leaves_no_other_file(self) -> None:
        self.mirror.save(_SUMMARY, "first")
        self.mirror.save(_SUMMARY, "second")
        self.assertEqual(self.mirror.read(_SUMMARY), "second")
        self.assertEqual(len(list(self.root.iterdir())), 1)
