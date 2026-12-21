import tempfile
import threading
import time
import unittest
from pathlib import Path

from wyndis_ai.state.backup.files import belongs_in_backup
from wyndis_ai.state.folder import State

_VIEWER = "notes/viewers/viewer_one-1001.md"


class StateTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "data"
        self.state = State(self.root)
        self.folder = self.state.folder(self.root / "notes")

    def test_a_folder_must_be_inside_the_data_folder(self) -> None:
        with self.assertRaises(ValueError):
            self.state.folder(self.root.parent / "elsewhere")

    def test_writes_a_file_whole_creating_its_folder_and_leaving_no_partial_file(self) -> None:
        file = self.folder.path / "topics" / "schedule.md"
        self.folder.write(file, b"2026-12-01 12:00 streams on Sundays\n")
        self.assertEqual(file.read_bytes(), b"2026-12-01 12:00 streams on Sundays\n")
        self.assertEqual([path.name for path in file.parent.iterdir()], ["schedule.md"])

    def test_reads_a_file_s_text_and_nothing_for_a_missing_file(self) -> None:
        file = self.folder.path / "notes.md"
        self.assertEqual(self.folder.read(file), "")
        self.folder.write(file, "2026-12-01 12:00 says “gg”\n".encode())
        self.assertEqual(self.folder.read(file), "2026-12-01 12:00 says “gg”\n")

    def test_reads_bytes_that_are_not_utf8_as_replacement_characters_with_a_warning(self) -> None:
        file = self.folder.path / "notes.md"
        self.folder.write(file, b"likes t\xffa\n")
        with self.assertLogs("wyndis_ai.state.folder", "WARNING") as logs:
            self.assertEqual(self.folder.read(file), "likes t\ufffda\n")
        self.assertIn("notes/notes.md", logs.output[0])

    def test_rewrites_from_the_current_text_and_from_nothing_for_a_missing_file(self) -> None:
        file = self.folder.path / "notes.md"
        self.folder.rewrite(file, lambda text: text + "one\n")
        self.folder.rewrite(file, lambda text: text + "two\n")
        self.assertEqual(file.read_text("utf-8"), "one\ntwo\n")

    def test_a_write_waits_while_another_holder_has_the_lock(self) -> None:
        events: list[str] = []

        def hold_for_a_while() -> None:
            with self.state.batch():
                events.append("held")
                time.sleep(0.3)
                events.append("let go")

        holder = threading.Thread(target=hold_for_a_while)
        holder.start()
        while not events:
            time.sleep(0.01)
        self.folder.write(self.folder.path / "notes.md", b"x")
        events.append("written")
        holder.join()
        self.assertEqual(events, ["held", "let go", "written"])

    def test_a_deletion_removes_the_file_and_leaves_a_marker_until_it_is_forgotten(self) -> None:
        file = self.root / _VIEWER
        self.folder.write(file, b"2026-12-01 10:00 likes tea\n")
        with self.state.batch() as batch:
            batch.delete(file)
        self.assertFalse(file.exists())
        self.assertEqual(self.state.deleted_keys(), [_VIEWER])
        self.state.forget_deletion(_VIEWER)
        self.assertEqual(self.state.deleted_keys(), [])

    def test_the_lock_and_the_markers_are_dot_files_that_the_backup_leaves_out(self) -> None:
        file = self.root / _VIEWER
        self.folder.write(file, b"x")
        with self.state.batch() as batch:
            batch.delete(file)
        keys = [path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file()]
        self.assertEqual(sorted(keys), [f".deleted/{_VIEWER}", ".state.lock"])
        self.assertFalse(any(belongs_in_backup(key) for key in keys))
