import json
import tempfile
import unittest
from pathlib import Path

from wyndis_ai.state.changes.format import Changes, ChangesError

_VIEWER = "notes/alice/viewers/viewer_one-1001.md"
_COMMUNITY = "notes/alice/community.md"


class ChangesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "changes"

    def lay_out(self, fingerprints: object, contents: dict[str, bytes]) -> None:
        self.folder.mkdir()
        (self.folder / "fingerprints.json").write_text(json.dumps(fingerprints), "utf-8")
        for path, content in contents.items():
            file = self.folder / "files" / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)

    def test_reads_the_fingerprints_from_before_and_the_contents(self) -> None:
        self.lay_out({_COMMUNITY: None, _VIEWER: "abc"}, {_COMMUNITY: b"x\n"})
        self.assertEqual(Changes.read(self.folder), Changes({_COMMUNITY: None, _VIEWER: "abc"}, {_COMMUNITY: b"x\n"}))

    def test_what_was_written_reads_back_the_same(self) -> None:
        for changes in (Changes({_COMMUNITY: None, _VIEWER: "abc"}, {_COMMUNITY: b"\xff\n"}), Changes({}, {})):
            with self.subTest(changes=changes):
                folder = self.root / str(len(changes.fingerprints_before))
                changes.write(folder)
                self.assertEqual(Changes.read(folder), changes)

    def test_never_reads_a_listed_path_outside_the_folder(self) -> None:
        outside = self.root / "outside.md"
        outside.write_bytes(b"private\n")
        listed = {str(outside): None, "../../outside.md": None}
        self.lay_out(listed, {})
        self.assertEqual(Changes.read(self.folder), Changes(dict(listed), {}))

    def test_refuses_a_file_that_the_fingerprints_do_not_list(self) -> None:
        self.lay_out({}, {_COMMUNITY: b"x\n"})
        with self.assertRaisesRegex(ChangesError, f"^not in fingerprints.json: {_COMMUNITY}$"):
            Changes.read(self.folder)

    def test_refuses_fingerprints_that_are_not_a_map_of_paths_to_fingerprints(self) -> None:
        self.lay_out(["abc"], {})
        with self.assertRaisesRegex(ChangesError, "^fingerprints.json: "):
            Changes.read(self.folder)

    def test_does_not_write_into_a_folder_that_exists(self) -> None:
        self.folder.mkdir()
        with self.assertRaises(FileExistsError):
            Changes({_COMMUNITY: None}, {_COMMUNITY: b"x\n"}).write(self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])
