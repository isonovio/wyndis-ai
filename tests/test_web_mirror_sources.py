import tempfile
import unittest
from pathlib import Path

from folders import folder_at
from wyndis_ai.state.web_mirror.sources import Sources, is_web_address
from wyndis_ai.state.web_mirror.store import WebMirror

_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://archive.example/rules.txt"


class SourcesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.mirror = WebMirror(folder_at(self.folder / "web-mirror"))
        self.sources = Sources(self.mirror)
        self.notes = self.folder / "alice.md"
        self.notes.write_text("CHANNEL NOTES\n", "utf-8")

    def test_a_web_address_is_one_that_starts_with_https(self) -> None:
        self.assertTrue(is_web_address(_ARCHIVE))
        self.assertFalse(is_web_address("prompts/alice.md"))

    def test_reads_a_path_from_disk_and_a_web_address_from_its_copy_in_order(self) -> None:
        self.mirror.save(_ARCHIVE, "ARCHIVE\n")
        expected = {_ARCHIVE: "ARCHIVE", str(self.notes): "CHANNEL NOTES"}
        self.assertEqual(self.sources.read([_ARCHIVE, str(self.notes)]), expected)
        self.assertEqual(self.sources.texts([str(self.notes), _ARCHIVE]), ["CHANNEL NOTES", "ARCHIVE"])

    def test_leaves_out_a_page_not_mirrored_yet_and_an_empty_file(self) -> None:
        empty = self.folder / "empty.md"
        empty.write_text("\n", "utf-8")
        self.assertEqual(self.sources.texts([_RULES, str(empty), str(self.notes)]), ["CHANNEL NOTES"])

    def test_reads_a_refreshed_copy_the_next_time(self) -> None:
        self.mirror.save(_ARCHIVE, "BEFORE")
        self.assertEqual(self.sources.texts([_ARCHIVE]), ["BEFORE"])
        self.mirror.save(_ARCHIVE, "AFTER")
        self.assertEqual(self.sources.texts([_ARCHIVE]), ["AFTER"])

    def test_a_missing_file_is_an_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.sources.texts([str(self.folder / "missing.md")])
