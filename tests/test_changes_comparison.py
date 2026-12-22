import hashlib
import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.changes.comparison import Difference, compare, fingerprint_of


class FingerprintTests(unittest.TestCase):
    def test_is_the_sha256_of_the_content_and_none_for_a_missing_file(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "notes.md"
            self.assertIsNone(fingerprint_of(file))
            file.write_bytes(b"2026-12-01 10:00 likes tea\n")
            self.assertEqual(fingerprint_of(file), hashlib.sha256(b"2026-12-01 10:00 likes tea\n").hexdigest())


class CompareTests(unittest.TestCase):
    def test_sorts_out_what_was_replaced_created_and_deleted(self) -> None:
        before = {"same.md": "1", "edited.md": "1", "removed.md": "1"}
        after = {"same.md": "1", "edited.md": "2", "new.md": "1"}
        difference = compare(before, after)
        self.assertEqual(difference, Difference(replaced=["edited.md"], created=["new.md"], deleted=["removed.md"]))
        self.assertEqual(difference.paths, ["edited.md", "new.md", "removed.md"])

    def test_none_is_the_same_as_a_missing_path(self) -> None:
        difference = compare({"new.md": None, "never.md": None}, {"new.md": "1", "absent.md": None})
        self.assertEqual(difference, Difference(replaced=[], created=["new.md"], deleted=[]))
