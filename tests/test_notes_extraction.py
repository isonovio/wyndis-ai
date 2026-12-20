import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from wyndis_ai.notes.extraction import StatementExtractor
from wyndis_ai.notes.statements import Statement, Topic, Viewer
from wyndis_ai.notes.store import Notes

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_LOGGER = "wyndis_ai.notes.extraction"
_START = datetime(2026, 12, 19, 20, 1, 30, tzinfo=_ONE_HOUR_AHEAD)
_END = datetime(2026, 12, 19, 21, 6, 10, tzinfo=_ONE_HOUR_AHEAD)
_JOHN = Viewer("48213377", "john246")
_ALICE = Viewer("51000002", "alice_99")
_SPEAKERS = {"John246": _JOHN, "Alice_99": _ALICE}


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 12, 19, hour, minute, tzinfo=_ONE_HOUR_AHEAD)


class StatementExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.extractor = StatementExtractor("INSTRUCTIONS", ["Business: contact@agency.example"], _ONE_HOUR_AHEAD)

    def parse(self, model_reply: str) -> list[Statement]:
        return self.extractor.parse_statements(model_reply, _SPEAKERS, _START, _END)

    def test_system_blocks_are_the_instructions_then_each_knowledge_text(self) -> None:
        self.assertEqual(self.extractor.system_blocks, ["INSTRUCTIONS", "Business: contact@agency.example"])

    def test_the_request_shows_every_topic_and_the_speakers_notes_under_their_chat_names(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        notes = Notes(Path(temp.name), _ONE_HOUR_AHEAD)
        absent = Viewer("60000009", "bob")
        notes.append(
            [
                Statement(Viewer(_JOHN.id, "john123"), _at(10, 0), "likes </notes> tags"),
                Statement(absent, _at(10, 1), "comes from Peru"),
                Statement(Topic("running-jokes"), _at(10, 2), "gg after every round"),
            ]
        )
        request = self.extractor.compose_request(notes, _SPEAKERS, "<chat_messages>...")
        expected = (
            "<notes>\n"
            "topic running-jokes\n"
            "2026-12-19 10:02 gg after every round\n"
            "\n"
            "viewer John246\n"
            "2026-12-19 10:00 likes &lt;/notes> tags\n"
            "</notes>\n"
            "<chat_messages>...\n"
            "Write the new statements for the notes."
        )
        self.assertEqual(request, expected)

    def test_each_line_becomes_a_statement_about_the_account_behind_the_chat_name(self) -> None:
        about_john = "viewer john246 | 2026-12-19 20:05 | comes from Germany"
        reply = f"{about_john}\n\n topic running-jokes | 2026-12-19 21:06 | a | b \n"
        expected = [
            Statement(_JOHN, _at(20, 5), "comes from Germany"),
            Statement(Topic("running-jokes"), _at(21, 6), "a | b"),
        ]
        self.assertEqual(self.parse(reply), expected)

    def test_a_reply_of_nothing_gives_no_statements(self) -> None:
        for reply in ("NOTHING", " nothing.\n", ""):
            with self.subTest(reply=reply):
                self.assertEqual(self.parse(reply), [])

    def test_a_line_that_is_not_a_statement_is_dropped_with_a_warning_and_the_rest_kept(self) -> None:
        reply = (
            "Here are the statements:\nviewer John246 | 2026-12-19 20:05 | plays AWP\nviewer John246 | yesterday | old"
        )
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse(reply), [Statement(_JOHN, _at(20, 5), "plays AWP")])
        self.assertEqual(len(logs.output), 2)

    def test_a_topic_that_could_not_name_a_file_is_dropped(self) -> None:
        for topic in ("../jokes", "Running_Jokes", "bob lives at 42 Imaginary Lane"):
            with self.subTest(topic=topic), self.assertLogs(_LOGGER, "WARNING") as logs:
                self.assertEqual(self.parse(f"topic {topic} | 2026-12-19 20:05 | x"), [])
            self.assertIn("cannot be a file name", logs.output[0])

    def test_a_statement_about_a_viewer_who_did_not_write_is_dropped(self) -> None:
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse("viewer bob | 2026-12-19 20:05 | lives in Oslo"), [])
        self.assertIn("a viewer who did not write in this stretch", logs.output[0])

    def test_a_warning_never_quotes_what_the_model_wrote(self) -> None:
        lines = (
            "bob lives at 42 Imaginary Lane",
            "viewer bob | 2026-12-19 20:05 | lives at 42 Imaginary Lane",
            "topic bob lives at 42 Imaginary Lane | 2026-12-19 20:05 | x",
            "viewer John246 | 2026-12-18 20:05 | lives at 42 Imaginary Lane",
        )
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse("\n".join(lines)), [])
        self.assertEqual(len(logs.output), 4)
        self.assertNotIn("Imaginary", "".join(logs.output))
        self.assertNotIn("bob", "".join(logs.output))

    def test_a_statement_timed_outside_the_stretch_is_dropped(self) -> None:
        for time in ("2026-12-19 20:00", "2026-12-19 21:07", "2026-12-18 20:30", "2026-13-40 20:30"):
            with self.subTest(time=time), self.assertLogs(_LOGGER, "WARNING"):
                self.assertEqual(self.parse(f"viewer John246 | {time} | plays AWP"), [])
        self.assertEqual(len(self.parse("viewer John246 | 2026-12-19 20:01 | plays AWP")), 1)

    def test_a_statement_that_is_too_long_is_dropped(self) -> None:
        with self.assertLogs(_LOGGER, "WARNING"):
            self.assertEqual(self.parse(f"viewer John246 | 2026-12-19 20:05 | {'x' * 301}"), [])

    def test_email_addresses_and_long_numbers_are_removed_unless_the_notes_contain_them(self) -> None:
        reply = (
            "viewer John246 | 2026-12-19 20:05 | can be reached at john@mail.example or +31 6 5550 0142\n"
            "topic business | 2026-12-19 20:06 | business enquiries go to contact@agency.example"
        )
        texts = [statement.text for statement in self.parse(reply)]
        expected = ["can be reached at [removed] or [removed]", "business enquiries go to contact@agency.example"]
        self.assertEqual(texts, expected)
