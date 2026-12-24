import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.changes.comparison import fingerprint_of
from wyndis_ai.state.changes.format import Changes
from wyndis_ai.state.changes.merge import merge
from wyndis_ai.state.changes.write import write_changes
from wyndis_ai.state.folder import State

_VIEWER = "notes/alice/viewers/viewer_one-1001.md"
_COMMUNITY = "notes/alice/community.md"
_NEW_VIEWER = "notes/alice/viewers/viewer_two-1002.md"
_DIGEST = "chat/alice/digest.md"


class WriteChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.before = folder / "before"
        self.after = folder / "after"
        self.changes_folder = folder / "changes"

    def write(self, root: Path, path: str, content: bytes) -> None:
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def edit_every_way(self) -> None:
        for root in (self.before, self.after):
            self.write(root, _DIGEST, b"2026-12-01 20:00 to 23:00\nplayed ranked\n")
        self.write(self.before, _VIEWER, b"2026-12-01 10:00 likes tea\n")
        self.write(self.after, _VIEWER, b"2026-12-01 10:00 likes green tea\n")
        self.write(self.before, _COMMUNITY, b"2026-12-01 10:00 chat asks for Sunday streams\n")
        self.write(self.after, _NEW_VIEWER, b"2026-12-01 10:00 plays Mirage\n")

    def test_lists_only_the_paths_whose_files_differ(self) -> None:
        self.edit_every_way()
        write_changes(self.before, self.after, self.changes_folder)
        expected = Changes(
            fingerprints_before={
                _NEW_VIEWER: None,
                _COMMUNITY: fingerprint_of(self.before / _COMMUNITY),
                _VIEWER: fingerprint_of(self.before / _VIEWER),
            },
            contents_after={
                _NEW_VIEWER: b"2026-12-01 10:00 plays Mirage\n",
                _VIEWER: b"2026-12-01 10:00 likes green tea\n",
            },
        )
        self.assertEqual(Changes.read(self.changes_folder), expected)

    def test_merged_into_the_state_at_before_they_give_the_files_at_after(self) -> None:
        self.edit_every_way()
        write_changes(self.before, self.after, self.changes_folder)
        state, after = State(self.before), State(self.after)
        merge(state, Changes.read(self.changes_folder))
        self.assertEqual(state.paths(), after.paths())
        for path in after.paths():
            self.assertEqual(state.file_of(path).read_bytes(), after.file_of(path).read_bytes())

    def test_leaves_out_dot_files_on_either_side(self) -> None:
        self.write(self.before, ".DS_Store", b"x")
        self.write(self.after, "notes/.DS_Store", b"y")
        self.write(self.after, ".git/HEAD", b"ref: refs/heads/main\n")
        write_changes(self.before, self.after, self.changes_folder)
        self.assertEqual(Changes.read(self.changes_folder), Changes({}, {}))
