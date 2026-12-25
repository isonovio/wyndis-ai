import tempfile
import unittest
from datetime import UTC
from pathlib import Path

from chat_samples import minute_after_start
from folders import folder_at
from wyndis_ai.notes.prompt import render_notes
from wyndis_ai.notes.statements import Statement, Subject, Viewer, WholeCommunity
from wyndis_ai.notes.store import Notes

_JOHN = Viewer("48213377", "john123")
_ALICE = Viewer("51000002", "alice")
_COMMUNITY = WholeCommunity()


class RenderNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Notes(folder_at(Path(temp.name) / "notes"), UTC, 1000)

    def note(self, subject: Subject, text: str) -> None:
        self.notes.append([Statement(subject, minute_after_start(0), text)])

    def render_with_every_viewer(self) -> str:
        return render_notes(self.notes, {viewer.name: viewer for viewer in self.notes.viewers()})

    def headings(self) -> list[str]:
        return [section.splitlines()[0] for section in self.render_with_every_viewer().split("\n\n")]

    def test_without_notes_there_is_nothing(self) -> None:
        self.assertEqual(self.render_with_every_viewer(), "")

    def test_every_subject_is_its_heading_and_its_statements_with_the_community_first(self) -> None:
        self.note(_JOHN, "comes from Germany")
        self.note(_COMMUNITY, "chat says gg after every round")
        self.note(_ALICE, "plays support")
        expected = (
            "community\n2026-12-19 19:00 chat says gg after every round\n\n"
            "viewer alice\n2026-12-19 19:00 plays support\n\n"
            "viewer john123\n2026-12-19 19:00 comes from Germany"
        )
        self.assertEqual(self.render_with_every_viewer(), expected)

    def test_viewers_are_only_the_given_ones_under_the_names_given_for_them(self) -> None:
        self.note(_JOHN, "comes from Germany")
        self.note(_COMMUNITY, "chat says gg after every round")
        self.note(_ALICE, "plays support")
        self.note(Viewer("60000009", "kim"), "plays entry")
        speakers = {"John123": _JOHN, "Newcomer": Viewer("70000001", "newcomer")}
        expected = (
            "community\n2026-12-19 19:00 chat says gg after every round\n\n"
            "viewer John123\n2026-12-19 19:00 comes from Germany"
        )
        self.assertEqual(render_notes(self.notes, speakers), expected)

    def test_a_renamed_viewer_is_headed_by_the_new_name_and_keeps_their_place(self) -> None:
        self.note(_JOHN, "comes from Germany")
        self.note(Viewer("60000009", "kim"), "plays entry")
        self.notes.record_names([Viewer(_JOHN.id, "zed")], minute_after_start(5))
        self.assertEqual(self.headings(), ["viewer zed", "viewer kim"])

    def test_the_order_does_not_depend_on_which_subject_was_written_to_last(self) -> None:
        self.note(_ALICE, "plays support")
        self.note(_JOHN, "comes from Germany")
        self.note(_ALICE, "moved to Spain")
        self.assertEqual(self.headings(), ["viewer alice", "viewer john123"])
