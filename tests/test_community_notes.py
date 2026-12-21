import tempfile
import unittest
from datetime import UTC
from pathlib import Path

from chat_samples import minute_after_start
from folders import folder_at
from wyndis_ai.answer.community_notes import render_community_notes
from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.notes.store import Notes

_JOHN = Viewer("48213377", "john123")
_ALICE = Viewer("51000002", "alice")
_JOKES = Topic("running-jokes")


class RenderCommunityNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Notes(folder_at(Path(temp.name) / "notes"), UTC)

    def note(self, subject: Subject, text: str) -> None:
        self.notes.append([Statement(subject, minute_after_start(0), text)])

    def headings(self) -> list[str]:
        return [section.splitlines()[0] for section in render_community_notes(self.notes).split("\n\n")]

    def test_without_notes_there_is_nothing(self) -> None:
        self.assertEqual(render_community_notes(self.notes), "")

    def test_every_subject_is_its_heading_and_its_statements_with_topics_first(self) -> None:
        self.note(_JOHN, "comes from Germany")
        self.note(_JOKES, "gg after every round")
        self.note(_ALICE, "plays support")
        expected = (
            "topic running-jokes\n2026-12-19 19:00 gg after every round\n\n"
            "viewer alice\n2026-12-19 19:00 plays support\n\n"
            "viewer john123\n2026-12-19 19:00 comes from Germany"
        )
        self.assertEqual(render_community_notes(self.notes), expected)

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
