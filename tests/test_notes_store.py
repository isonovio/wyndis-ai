import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from folders import folder_at
from wyndis_ai.notes.statements import Statement, Subject, Viewer, WholeCommunity
from wyndis_ai.notes.store import Notes

_JOHN = Viewer("48213377", "john123")
_ALICE = Viewer("51000002", "alice")
_COMMUNITY = WholeCommunity()
_MAX_COMMUNITY_CHARACTERS = 90


def _at(day: int) -> datetime:
    return datetime(2026, 12, day, 15, 20, tzinfo=UTC)


def _statement(subject: Subject, day: int, text: str) -> Statement:
    return Statement(subject, _at(day), text)


class NotesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "notes" / "demo"
        self.notes = Notes(folder_at(self.root), UTC, _MAX_COMMUNITY_CHARACTERS)

    def files(self) -> list[str]:
        return sorted(file.relative_to(self.root).as_posix() for file in self.root.rglob("*") if file.is_file())

    def test_without_files_there_are_no_viewers_and_nothing_to_read(self) -> None:
        self.assertEqual(self.notes.viewers(), [])
        self.assertEqual((self.notes.read(_JOHN), self.notes.read(_COMMUNITY)), ("", ""))

    def test_a_viewer_gets_a_file_named_by_login_and_id_and_the_community_has_one_file(self) -> None:
        jokes = [
            _statement(_COMMUNITY, 2, "chat says gg every round"),
            _statement(_COMMUNITY, 3, "chat ships two mods"),
        ]
        self.notes.append([_statement(_JOHN, 1, "comes from Germany"), *jokes])
        self.assertEqual(self.files(), ["community.md", "viewers/john123-48213377.md"])
        text = (self.root / "viewers/john123-48213377.md").read_text("utf-8")
        self.assertEqual(text, "2026-12-01 15:20 comes from Germany\n")
        lines = ["2026-12-02 15:20 chat says gg every round", "2026-12-03 15:20 chat ships two mods"]
        self.assertEqual(self.notes.read(_COMMUNITY).splitlines(), lines)

    def test_about_the_community_only_the_newest_statements_that_fit_are_read_and_all_are_kept(self) -> None:
        lines = [f"2026-12-0{day} 15:20 chat jokes about round {day}" for day in range(1, 6)]
        for day in range(1, 6):
            self.notes.append([_statement(_COMMUNITY, day, f"chat jokes about round {day}")])
        self.assertEqual(self.notes.read(_COMMUNITY).splitlines(), lines[-2:])
        self.assertEqual((self.root / "community.md").read_text("utf-8").splitlines(), lines)

    def test_about_a_viewer_every_statement_is_read(self) -> None:
        self.notes.append([_statement(_JOHN, day, "x" * _MAX_COMMUNITY_CHARACTERS) for day in range(1, 4)])
        self.assertEqual(len(self.notes.read(_JOHN).splitlines()), 3)

    def test_later_statements_are_appended_below_the_earlier_ones(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "favourite team is Falcons")])
        self.notes.append(
            [_statement(_ALICE, 2, "plays support"), _statement(_JOHN, 3, "favourite team is now Vitality")]
        )
        expected = "2026-12-01 15:20 favourite team is Falcons\n2026-12-03 15:20 favourite team is now Vitality"
        self.assertEqual(self.notes.read(_JOHN), expected)
        self.assertEqual(self.files(), ["viewers/alice-51000002.md", "viewers/john123-48213377.md"])

    def test_statements_about_one_subject_keep_the_order_they_came_in(self) -> None:
        self.notes.append([_statement(_JOHN, 5, "b"), _statement(_ALICE, 1, "x"), _statement(_JOHN, 4, "a")])
        self.assertEqual(self.notes.read(_JOHN), "2026-12-05 15:20 b\n2026-12-04 15:20 a")

    def test_a_line_added_by_hand_without_a_final_newline_is_kept_whole(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "comes from Germany")])
        with (self.root / "viewers/john123-48213377.md").open("a", encoding="utf-8") as file:
            file.write("2026-12-02 10:00 added by hand")
        self.notes.append([_statement(_JOHN, 3, "plays AWP")])
        lines = ["2026-12-01 15:20 comes from Germany", "2026-12-02 10:00 added by hand", "2026-12-03 15:20 plays AWP"]
        self.assertEqual(self.notes.read(_JOHN).splitlines(), lines)

    def test_the_same_account_under_a_new_name_keeps_its_file(self) -> None:
        renamed = Viewer(_JOHN.id, "john246")
        self.notes.append([_statement(_JOHN, 1, "comes from Germany")])
        self.notes.append([_statement(renamed, 9, "plays AWP")])
        self.assertEqual(self.files(), ["viewers/john123-48213377.md"])
        self.assertEqual(self.notes.read(renamed), "2026-12-01 15:20 comes from Germany\n2026-12-09 15:20 plays AWP")

    def test_another_account_with_the_old_name_gets_its_own_file(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "comes from Germany")])
        self.notes.append([_statement(Viewer("60000009", "john123"), 2, "comes from Peru")])
        self.assertEqual(self.files(), ["viewers/john123-48213377.md", "viewers/john123-60000009.md"])
        self.assertEqual(self.notes.read(_JOHN), "2026-12-01 15:20 comes from Germany")

    def test_record_names_notes_a_new_name_once_for_viewers_who_have_notes(self) -> None:
        renamed, stranger = Viewer(_JOHN.id, "john246"), Viewer("70000001", "newcomer")
        self.notes.append([_statement(_JOHN, 1, "comes from Germany")])
        self.notes.record_names([_JOHN, _ALICE, stranger], _at(2))
        self.assertEqual(self.files(), ["viewers/john123-48213377.md"])
        self.assertEqual(self.notes.read(_JOHN), "2026-12-01 15:20 comes from Germany")
        self.notes.record_names([renamed, stranger], _at(9))
        self.notes.record_names([renamed], _at(10))
        self.assertEqual(self.notes.read(_JOHN).splitlines()[1:], ["2026-12-09 15:20 now goes by john246"])

    def test_record_names_notes_each_further_name(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "comes from Germany")])
        for day, name in ((9, "john246"), (15, "mark"), (20, "john246")):
            self.notes.record_names([Viewer(_JOHN.id, name)], _at(day))
        renames = ["2026-12-09 15:20 now goes by john246", "2026-12-15 15:20 now goes by mark"]
        self.assertEqual(self.notes.read(_JOHN).splitlines()[1:], renames)

    def test_viewers_are_those_with_notes_under_the_name_they_were_last_seen_with(self) -> None:
        self.notes.append([_statement(_JOHN, 1, "comes from Germany"), _statement(_ALICE, 1, "plays support")])
        self.notes.record_names([Viewer(_JOHN.id, "john246")], _at(9))
        self.assertEqual(self.notes.viewers(), [_ALICE, Viewer(_JOHN.id, "john246")])

    def test_a_badly_named_viewer_file_is_skipped_with_a_warning(self) -> None:
        self.notes.append([_statement(_ALICE, 1, "plays support")])
        for path in ("viewers/made-by-hand.md", "viewers/nameless.md", "viewers/John-48213377.md"):
            (self.root / path).write_text("2026-12-02 10:00 x\n", "utf-8")
        (self.root / "viewers/renamed-60000009.md").write_text("2026-12-03 10:00 now goes by Renamed!\n", "utf-8")
        with self.assertLogs("wyndis_ai.notes.store", "WARNING") as logs:
            self.assertEqual(self.notes.viewers(), [_ALICE])
        self.assertEqual(len(logs.records), 4)

    def test_bytes_that_are_not_utf8_read_as_replacement_characters_and_are_fixed_by_the_next_append(self) -> None:
        file = self.root / "viewers/john123-48213377.md"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"2026-12-01 10:00 likes t\xffa\n")
        with self.assertLogs("wyndis_ai.state.files", "WARNING"):
            self.assertEqual(self.notes.read(_JOHN), "2026-12-01 10:00 likes t\ufffda")
            self.assertEqual(self.notes.viewers(), [_JOHN])
            self.notes.append([_statement(_JOHN, 3, "plays AWP")])
        self.assertEqual(file.read_text("utf-8"), "2026-12-01 10:00 likes t\ufffda\n2026-12-03 15:20 plays AWP\n")
