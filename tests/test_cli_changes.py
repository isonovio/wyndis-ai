import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner, Result

from wyndis_ai.cli.app import app
from wyndis_ai.state.changes.comparison import fingerprint_of
from wyndis_ai.state.changes.format import Changes

_VIEWER_NOTES = "notes/alice/viewers/viewer_one-1001.md"


class ChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.before = folder / "before"
        self.after = folder / "after"
        self.changes = folder / "changes"
        for root, content in ((self.before, b"2026-12-01 10:00 likes tea\n"), (self.after, b"edited\n")):
            (root / _VIEWER_NOTES).parent.mkdir(parents=True)
            (root / _VIEWER_NOTES).write_bytes(content)

    def write_changes(self) -> Result:
        return CliRunner().invoke(app, ["changes", str(self.before), str(self.after), str(self.changes)])

    def test_writes_a_folder_of_changes_that_merge_reads(self) -> None:
        result = self.write_changes()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(result.output, "")
        changes = Changes.read(self.changes)
        self.assertEqual(changes.fingerprints_before, {_VIEWER_NOTES: fingerprint_of(self.before / _VIEWER_NOTES)})
        self.assertEqual(changes.contents_after, {_VIEWER_NOTES: b"edited\n"})

    def test_a_changes_folder_that_exists_fails_with_a_message(self) -> None:
        self.changes.mkdir()
        result = self.write_changes()
        self.assertEqual(result.exit_code, 1)
        self.assertTrue(result.output.startswith("wyndis-ai: "), result.output)
        self.assertIn("File exists", result.output)
