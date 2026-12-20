import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from wyndis_ai.notes.statements import Statement, Subject
from wyndis_ai.notes.store import Notes

_JOHN = Subject("viewer", "john")
_ALICE = Subject("viewer", "alice")
_JOKES = Subject("topic", "running-jokes")


def _statement(subject: Subject, day: int, text: str) -> Statement:
    return Statement(subject, datetime(2026, 12, day, 15, 20, tzinfo=UTC), text)


class NotesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "notes" / "demo"
        self.notes = Notes(self.root, UTC)

    def files(self) -> list[str]:
        return sorted(path.relative_to(self.root).as_posix() for path in self.root.rglob("*") if path.is_file())

    def test_without_files_there_are_no_subjects_and_nothing_to_read(self) -> None:
        self.assertEqual(self.notes.subjects(), [])
        self.assertEqual(self.notes.read(_JOHN), "")
        self.assertEqual(self.notes.render([_JOHN, _JOKES]), "")

    def test_statements_go_to_one_file_per_subject_as_dated_lines(self) -> None:
        self.notes.append(
            [_statement(_JOHN, 1, "comes from Germany"), _statement(_JOKES, 2, "chat says gg after every round")]
        )
        self.assertEqual(self.files(), ["topics/running-jokes.md", "viewers/john.md"])
        self.assertEqual((self.root / "viewers/john.md").read_text("utf-8"), "2026-12-01 15:20 comes from Germany\n")
        self.assertEqual(self.notes.read(_JOKES), "2026-12-02 15:20 chat says gg after every round")

    def test_later_statements_are_appended_below_the_earlier_ones(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "favourite team is Falcons")])
        self.notes.append(
            [_statement(_ALICE, 2, "plays support"), _statement(_JOHN, 3, "favourite team is now Vitality")]
        )
        expected = "2026-12-01 15:20 favourite team is Falcons\n2026-12-03 15:20 favourite team is now Vitality"
        self.assertEqual(self.notes.read(_JOHN), expected)
        self.assertEqual(self.files(), ["viewers/alice.md", "viewers/john.md"])

    def test_statements_about_one_subject_keep_the_order_they_came_in(self) -> None:
        self.notes.append([_statement(_JOHN, 5, "b"), _statement(_ALICE, 1, "x"), _statement(_JOHN, 4, "a")])
        self.assertEqual(self.notes.read(_JOHN), "2026-12-05 15:20 b\n2026-12-04 15:20 a")

    def test_a_line_added_by_hand_without_a_final_newline_is_kept_whole(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "comes from Germany")])
        with (self.root / "viewers/john.md").open("a", encoding="utf-8") as file:
            file.write("2026-12-02 10:00 added by hand")
        self.notes.append([_statement(_JOHN, 3, "plays AWP")])
        lines = ["2026-12-01 15:20 comes from Germany", "2026-12-02 10:00 added by hand", "2026-12-03 15:20 plays AWP"]
        self.assertEqual(self.notes.read(_JOHN).splitlines(), lines)

    def test_subjects_are_the_files_with_valid_names_topics_first(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "a"), _statement(_JOKES, 1, "b"), _statement(_ALICE, 1, "c")])
        (self.root / "viewers" / "Not A Name.md").write_text("x", "utf-8")
        (self.root / "viewers" / ".john.md.partial").write_text("x", "utf-8")
        self.assertEqual(self.notes.subjects(), [_JOKES, _ALICE, _JOHN])

    def test_render_heads_each_subject_that_has_notes_with_its_name(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "comes from Germany"), _statement(_JOKES, 2, "gg after every round")])
        jokes = "topic running-jokes\n2026-12-02 15:20 gg after every round"
        john = "viewer john\n2026-12-01 15:20 comes from Germany"
        expected = f"{jokes}\n\n{john}"
        self.assertEqual(self.notes.render([_JOKES, _ALICE, _JOHN]), expected)
