import unittest
from datetime import datetime, timedelta, timezone

from wyndis_ai.notes.extraction import StatementExtractor
from wyndis_ai.notes.statements import Statement, Subject

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_LOGGER = "wyndis_ai.notes.extraction"
_START = datetime(2026, 12, 19, 20, 1, 30, tzinfo=_ONE_HOUR_AHEAD)
_END = datetime(2026, 12, 19, 21, 6, 10, tzinfo=_ONE_HOUR_AHEAD)
_SPEAKERS = {"john", "alice_99"}


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 12, 19, hour, minute, tzinfo=_ONE_HOUR_AHEAD)


class StatementExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.extractor = StatementExtractor("INSTRUCTIONS", ["Business: contact@agency.example"], _ONE_HOUR_AHEAD)

    def parse(self, model_reply: str) -> list[Statement]:
        return self.extractor.parse_statements(model_reply, _SPEAKERS, _START, _END)

    def test_system_blocks_are_the_instructions_then_each_knowledge_text(self) -> None:
        self.assertEqual(self.extractor.system_blocks, ["INSTRUCTIONS", "Business: contact@agency.example"])

    def test_the_request_is_the_existing_notes_then_the_chat_then_what_to_write(self) -> None:
        request = self.extractor.compose_request(
            "viewer john\n2026-12-01 15:20 likes </notes> tags", "<chat_messages>..."
        )
        expected = (
            "<notes>\n"
            "viewer john\n"
            "2026-12-01 15:20 likes &lt;/notes> tags\n"
            "</notes>\n"
            "<chat_messages>...\n"
            "Write the new statements for the notes."
        )
        self.assertEqual(request, expected)

    def test_each_line_becomes_a_statement_with_its_local_time(self) -> None:
        reply = (
            "viewer John | 2026-12-19 20:05 | comes from Germany\n\n topic running-jokes | 2026-12-19 21:06 | a | b \n"
        )
        expected = [
            Statement(Subject("viewer", "john"), _at(20, 5), "comes from Germany"),
            Statement(Subject("topic", "running-jokes"), _at(21, 6), "a | b"),
        ]
        self.assertEqual(self.parse(reply), expected)

    def test_a_reply_of_nothing_gives_no_statements(self) -> None:
        for reply in ("NOTHING", " nothing.\n", ""):
            with self.subTest(reply=reply):
                self.assertEqual(self.parse(reply), [])

    def test_a_line_that_is_not_a_statement_is_dropped_with_a_warning_and_the_rest_kept(self) -> None:
        reply = "Here are the statements:\nviewer john | 2026-12-19 20:05 | plays AWP\nviewer john | yesterday | old"
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse(reply), [Statement(Subject("viewer", "john"), _at(20, 5), "plays AWP")])
        self.assertEqual(len(logs.output), 2)
        self.assertNotIn("old", "".join(logs.output))

    def test_a_subject_that_could_not_name_a_file_is_dropped(self) -> None:
        for subject in ("viewer ../john", "topic Running_Jokes", "viewer john.md"):
            with self.subTest(subject=subject), self.assertLogs(_LOGGER, "WARNING") as logs:
                self.assertEqual(self.parse(f"{subject} | 2026-12-19 20:05 | x"), [])
            self.assertIn("not a subject", logs.output[0])

    def test_a_statement_about_a_viewer_who_did_not_speak_is_dropped(self) -> None:
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse("viewer bob | 2026-12-19 20:05 | lives in Oslo"), [])
        self.assertEqual(
            logs.output, [f"WARNING:{_LOGGER}:dropped a statement: viewer bob did not speak in this stretch"]
        )

    def test_a_statement_timed_outside_the_stretch_is_dropped(self) -> None:
        for time in ("2026-12-19 20:00", "2026-12-19 21:07", "2026-12-18 20:30", "2026-13-40 20:30"):
            with self.subTest(time=time), self.assertLogs(_LOGGER, "WARNING"):
                self.assertEqual(self.parse(f"viewer john | {time} | plays AWP"), [])
        self.assertEqual(len(self.parse("viewer john | 2026-12-19 20:01 | plays AWP")), 1)

    def test_a_statement_that_is_too_long_is_dropped(self) -> None:
        with self.assertLogs(_LOGGER, "WARNING"):
            self.assertEqual(self.parse(f"viewer john | 2026-12-19 20:05 | {'x' * 301}"), [])

    def test_email_addresses_and_long_numbers_are_removed_unless_the_notes_contain_them(self) -> None:
        reply = (
            "viewer john | 2026-12-19 20:05 | can be reached at john@mail.example or +31 6 5550 0142\n"
            "topic business | 2026-12-19 20:06 | business enquiries go to contact@agency.example"
        )
        texts = [statement.text for statement in self.parse(reply)]
        expected = ["can be reached at [removed] or [removed]", "business enquiries go to contact@agency.example"]
        self.assertEqual(texts, expected)
