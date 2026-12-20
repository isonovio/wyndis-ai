import os
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from chat_samples import minute_after_start
from wyndis_ai.answer.prompt import Question
from wyndis_ai.answer.relevant_notes import render_relevant_notes
from wyndis_ai.chat.messages import Author, ChatMessage
from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.notes.store import Notes

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_JOHN = Author("48213377", "john246", "John246")
_ALICE = Author("51000002", "alice", "Alice")
_CAROL = Author("54000005", "carol", "Carol")
_JOKES = Topic("running-jokes")


def _message(minute: int, author: Author) -> ChatMessage:
    return ChatMessage((minute_after_start(minute) - _EPOCH) // timedelta(microseconds=1), author, "hi")


def _viewer(author: Author) -> Viewer:
    return Viewer(author.id, author.name)


class RenderRelevantNotesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.notes = Notes(Path(temp.name), UTC)
        self.updates = 0

    def note(self, subject: Subject, text: str) -> None:
        self.notes.append([Statement(subject, minute_after_start(0), text)])
        self.updates += 1
        for file in self.notes.root.rglob("*.md"):
            if file.read_text("utf-8").strip().endswith(text):
                os.utime(file, (self.updates, self.updates))

    def headings(self, asker: str, text: str, *live: ChatMessage, max_characters: int = 10_000) -> list[str]:
        rendered = render_relevant_notes(
            self.notes, Question(asker, text, minute_after_start(9)), list(live), max_characters
        )
        return [section.splitlines()[0] for section in rendered.split("\n\n")] if rendered else []

    def test_without_notes_there_is_nothing(self) -> None:
        self.assertEqual(self.headings("Alice", "hi", _message(1, _ALICE)), [])

    def test_each_subject_is_its_heading_and_its_statements(self) -> None:
        self.note(_JOKES, "gg after every round")
        rendered = render_relevant_notes(self.notes, Question("Alice", "hi", minute_after_start(9)), [], 10_000)
        self.assertEqual(rendered, "topic running-jokes\n2026-12-19 19:00 gg after every round")

    def test_the_asker_comes_first_then_those_named_then_topics_live_chatters_and_the_latest_updated(self) -> None:
        self.note(Viewer("60000009", "quiet_old"), "a")
        self.note(Viewer("60000010", "quiet_new"), "b")
        for subject in (_viewer(_CAROL), _viewer(_ALICE), _viewer(_JOHN), _JOKES):
            self.note(subject, "c")
        live = [_message(1, _CAROL), _message(2, _JOHN), _message(3, _ALICE)]
        headings = self.headings("Alice", "is @john246 around?", *live)
        expected = [
            "viewer Alice",
            "viewer John246",
            "topic running-jokes",
            "viewer Carol",
            "viewer quiet_new",
            "viewer quiet_old",
        ]
        self.assertEqual(headings, expected)

    def test_a_viewer_who_is_not_in_chat_is_found_by_the_name_they_were_last_seen_with(self) -> None:
        self.note(Viewer("48213377", "john123"), "comes from Germany")
        self.notes.record_names([Viewer("48213377", "john246")], minute_after_start(5))
        os.utime(self.notes.root / "viewers" / "john123-48213377.md", (1, 1))
        self.note(Viewer("60000009", "other"), "x")
        self.assertEqual(self.headings("Alice", "where is John246 from?")[0], "viewer john246")
        self.assertEqual(self.headings("Alice", "where is john123 from?")[0], "viewer other")

    def test_a_viewer_in_chat_is_headed_by_the_name_shown_in_chat(self) -> None:
        self.note(Viewer("48213377", "john123"), "comes from Germany")
        self.assertEqual(self.headings("Alice", "hi", _message(1, _JOHN)), ["viewer John246"])

    def test_live_chatters_are_taken_latest_first(self) -> None:
        for author in (_JOHN, _ALICE, _CAROL):
            self.note(_viewer(author), "x")
        live = [_message(1, _ALICE), _message(2, _CAROL), _message(3, _ALICE), _message(4, _JOHN)]
        self.assertEqual(self.headings("Someone", "hi", *live), ["viewer John246", "viewer Alice", "viewer Carol"])

    def test_a_subject_that_does_not_fit_the_budget_is_left_out_whole_and_smaller_ones_still_go_in(self) -> None:
        self.note(_viewer(_ALICE), "short")
        self.note(_JOKES, "x" * 200)
        self.note(Viewer("60000009", "quiet"), "short")
        headings = self.headings("Alice", "hi", _message(1, _ALICE), max_characters=120)
        self.assertEqual(headings, ["viewer Alice", "viewer quiet"])
        self.assertEqual(self.headings("Alice", "hi", _message(1, _ALICE), max_characters=10), [])
