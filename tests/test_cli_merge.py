import json
import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner, Result

from wyndis_ai.cli.app import app
from wyndis_ai.state.changes.comparison import fingerprint_of

_VIEWER_NOTES = "notes/alice/viewers/viewer_one-1001.md"
_COMMUNITY_NOTES = "notes/alice/community.md"
_DIGEST = "speech/alice/digest.md"


class MergeTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.state_root = folder / "state"
        self.changes = folder / "changes"
        self.write(_VIEWER_NOTES, b"2026-12-01 10:00 likes tea\n")
        self.write(_COMMUNITY_NOTES, b"2026-12-01 10:00 chat asks for Sunday streams\n")

    def write(self, path: str, content: bytes) -> None:
        file = self.state_root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def changes_of(self, contents: dict[str, bytes | None]) -> None:
        before = {path: fingerprint_of(self.state_root / path) for path in contents}
        self.changes.mkdir()
        (self.changes / "fingerprints.json").write_text(json.dumps(before), "utf-8")
        for path, content in contents.items():
            if content is not None:
                (self.changes / "files" / path).parent.mkdir(parents=True, exist_ok=True)
                (self.changes / "files" / path).write_bytes(content)

    def merge(self) -> Result:
        return CliRunner().invoke(app, ["merge", str(self.state_root), str(self.changes)])

    def test_prints_each_file_it_replaced_created_or_deleted(self) -> None:
        self.changes_of({_VIEWER_NOTES: b"2026-12-01 10:00 likes green tea\n", _COMMUNITY_NOTES: None, _DIGEST: b"x\n"})
        result = self.merge()
        self.assertEqual(result.exit_code, 0, result.output)
        expected = f"replaced {_VIEWER_NOTES}\ncreated {_DIGEST}\ndeleted {_COMMUNITY_NOTES}\n"
        self.assertEqual(result.output, expected)
        self.assertFalse((self.state_root / _COMMUNITY_NOTES).exists())

    def test_says_so_when_nothing_changes(self) -> None:
        self.changes_of({_VIEWER_NOTES: b"2026-12-01 10:00 likes tea\n"})
        result = self.merge()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(result.output, "nothing to change\n")

    def test_a_file_changed_since_fails_with_a_message_and_changes_nothing(self) -> None:
        self.changes_of({_VIEWER_NOTES: b"edited\n"})
        self.write(_VIEWER_NOTES, b"2026-12-01 10:00 likes tea\n2026-12-02 10:00 plays support\n")
        result = self.merge()
        self.assertEqual(result.exit_code, 1)
        expected = f"wyndis-ai: no longer as the changes found it, so nothing was merged: {_VIEWER_NOTES}\n"
        self.assertEqual(result.output, expected)
        self.assertIn(b"plays support", (self.state_root / _VIEWER_NOTES).read_bytes())

    def test_a_malformed_folder_of_changes_fails_with_a_message(self) -> None:
        self.changes.mkdir()
        (self.changes / "fingerprints.json").write_text("[]", "utf-8")
        result = self.merge()
        self.assertEqual(result.exit_code, 1)
        self.assertTrue(result.output.startswith("wyndis-ai: fingerprints.json: "), result.output)
