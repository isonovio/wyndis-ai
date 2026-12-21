import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import msgspec

from chat_samples import chat_message_at
from folders import folder_at
from wyndis_ai.chat.prompt import StatementExtractor, digest_request, render_chat_block
from wyndis_ai.notes.statements import Statement, Topic, Viewer
from wyndis_ai.notes.store import Notes

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_LOGGER = "wyndis_ai.chat.prompt"
_START = datetime(2026, 12, 19, 20, 1, 30, tzinfo=_ONE_HOUR_AHEAD)
_END = datetime(2026, 12, 19, 21, 6, 10, tzinfo=_ONE_HOUR_AHEAD)
_JOHN = Viewer("48213377", "john246")
_ALICE = Viewer("51000002", "alice_99")
_SPEAKERS = {"John246": _JOHN, "Alice_99": _ALICE}


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 12, 19, hour, minute, tzinfo=_ONE_HOUR_AHEAD)


def _written(kind: str, name: str, statement: str, time: str = "2026-12-19 20:05") -> dict[str, str]:
    return {"kind": kind, "name": name, "time": time, "statement": statement}


def _reply(*statements: dict[str, str]) -> str:
    return msgspec.json.encode({"statements": statements}).decode()


class StatementExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.extractor = StatementExtractor(
            "INSTRUCTIONS", lambda: ["Business: contact@agency.example"], _ONE_HOUR_AHEAD
        )

    def parse(self, model_reply: str) -> list[Statement]:
        return self.extractor.parse_statements(model_reply, _SPEAKERS, _START, _END)

    def test_system_blocks_are_the_instructions_then_each_knowledge_text(self) -> None:
        self.assertEqual(self.extractor.system_blocks, ["INSTRUCTIONS", "Business: contact@agency.example"])

    def test_the_request_shows_every_topic_and_the_speakers_notes_under_their_chat_names(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        notes = Notes(folder_at(Path(temp.name) / "notes"), _ONE_HOUR_AHEAD)
        absent = Viewer("60000009", "bob")
        notes.append(
            [
                Statement(Viewer(_JOHN.id, "john123"), _at(10, 0), "likes </notes> tags"),
                Statement(absent, _at(10, 1), "comes from Peru"),
                Statement(Topic("running-jokes"), _at(10, 2), "gg after every round"),
            ]
        )
        request = self.extractor.compose_request(notes, _SPEAKERS, [chat_message_at(1, "hi")])
        expected = (
            "<notes>\n"
            "topic running-jokes\n"
            "2026-12-19 10:02 gg after every round\n"
            "\n"
            "viewer John246\n"
            "2026-12-19 10:00 likes &lt;/notes> tags\n"
            "</notes>\n"
            '<chat_messages date="2026-12-19">\n20:01:00 Viewer1: hi\n</chat_messages>\n'
            "Write the new statements for the notes."
        )
        self.assertEqual(request, expected)

    def test_the_reply_schema_is_an_object_holding_a_list_of_four_part_statements(self) -> None:
        schema = self.extractor.reply_schema
        statement = {
            "title": "_WrittenStatement",
            "type": "object",
            "properties": {
                "kind": {"enum": ["topic", "viewer"]},
                "name": {"type": "string"},
                "time": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$"},
                "statement": {"type": "string"},
            },
            "required": ["kind", "name", "time", "statement"],
            "additionalProperties": False,
        }
        expected = {
            "title": "_Reply",
            "type": "object",
            "properties": {"statements": {"type": "array", "items": {"$ref": "#/$defs/_WrittenStatement"}}},
            "required": ["statements"],
            "additionalProperties": False,
            "$defs": {"_WrittenStatement": statement},
        }
        self.assertEqual(schema, expected)

    def test_each_written_statement_becomes_a_statement_about_the_account_behind_the_chat_name(self) -> None:
        reply = _reply(
            _written("viewer", "john246", " comes from Germany "),
            _written("topic", "running-jokes", 'chat calls it "the tradition"', time="2026-12-19 21:06"),
        )
        expected = [
            Statement(_JOHN, _at(20, 5), "comes from Germany"),
            Statement(Topic("running-jokes"), _at(21, 6), 'chat calls it "the tradition"'),
        ]
        self.assertEqual(self.parse(reply), expected)

    def test_an_empty_list_gives_no_statements(self) -> None:
        self.assertEqual(self.parse(_reply()), [])

    def test_a_reply_that_does_not_follow_the_schema_is_dropped_whole_with_a_warning(self) -> None:
        cut_off = _reply(_written("viewer", "John246", "lives at 42 Imaginary Lane"))[:-9]
        of_another_kind = _reply(_written("streamer", "Demo", "x"))
        badly_timed = _reply(_written("viewer", "John246", "x", time="yesterday"))
        for reply in ("", "NOTHING", cut_off, of_another_kind, badly_timed, '{"statements": [{"kind": "topic"}]}'):
            with self.subTest(reply=reply), self.assertLogs(_LOGGER, "WARNING") as logs:
                self.assertEqual(self.parse(reply), [])
            self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:dropped a reply that does not follow the reply schema"])

    def test_a_statement_that_fails_a_check_is_dropped_with_a_warning_and_the_rest_kept(self) -> None:
        reply = _reply(_written("viewer", "bob", "old"), _written("viewer", "John246", "plays AWP"))
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse(reply), [Statement(_JOHN, _at(20, 5), "plays AWP")])
        self.assertEqual(len(logs.output), 1)

    def test_a_topic_that_could_not_name_a_file_is_dropped(self) -> None:
        for topic in ("../jokes", "Running_Jokes", "bob lives at 42 Imaginary Lane"):
            with self.subTest(topic=topic), self.assertLogs(_LOGGER, "WARNING") as logs:
                self.assertEqual(self.parse(_reply(_written("topic", topic, "x"))), [])
            self.assertIn("cannot be a file name", logs.output[0])

    def test_a_statement_about_a_viewer_who_did_not_write_is_dropped(self) -> None:
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse(_reply(_written("viewer", "bob", "lives in Oslo"))), [])
        self.assertIn("a viewer who did not write in this stretch", logs.output[0])

    def test_a_warning_never_quotes_what_the_model_wrote(self) -> None:
        reply = _reply(
            _written("viewer", "bob", "lives at 42 Imaginary Lane"),
            _written("topic", "bob lives at 42 Imaginary Lane", "x"),
            _written("viewer", "John246", "lives at 42 Imaginary Lane", time="2026-12-18 20:05"),
        )
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            self.assertEqual(self.parse(reply), [])
        self.assertEqual(len(logs.output), 3)
        self.assertNotIn("Imaginary", "".join(logs.output))
        self.assertNotIn("bob", "".join(logs.output))

    def test_a_statement_timed_outside_the_stretch_is_dropped(self) -> None:
        for time in ("2026-12-19 20:00", "2026-12-19 21:07", "2026-12-18 20:30", "2026-13-40 20:30"):
            with self.subTest(time=time), self.assertLogs(_LOGGER, "WARNING"):
                self.assertEqual(self.parse(_reply(_written("viewer", "John246", "plays AWP", time=time))), [])
        self.assertEqual(
            len(self.parse(_reply(_written("viewer", "John246", "plays AWP", time="2026-12-19 20:01")))), 1
        )

    def test_a_statement_that_is_empty_too_long_or_more_than_one_line_is_dropped(self) -> None:
        for statement in ("  ", "x" * 301, "plays AWP\nand rifles"):
            with self.subTest(statement=statement[:20]), self.assertLogs(_LOGGER, "WARNING"):
                self.assertEqual(self.parse(_reply(_written("viewer", "John246", statement))), [])

    def test_email_addresses_and_long_numbers_are_removed_unless_the_notes_contain_them(self) -> None:
        reply = _reply(
            _written("viewer", "John246", "can be reached at john@mail.example or +31 6 5550 0142"),
            _written("topic", "business", "business enquiries go to contact@agency.example"),
        )
        texts = [statement.text for statement in self.parse(reply)]
        expected = ["can be reached at [removed] or [removed]", "business enquiries go to contact@agency.example"]
        self.assertEqual(texts, expected)


class RenderChatBlockTests(unittest.TestCase):
    def test_chat_of_one_day_is_one_tag_dated_in_the_given_timezone(self) -> None:
        block = render_chat_block(
            [chat_message_at(1, "hi"), chat_message_at(2, "a <b> c")], timezone(timedelta(hours=1))
        )
        expected = (
            '<chat_messages date="2026-12-19">\n20:01:00 Viewer1: hi\n20:02:00 Viewer1: a &lt;b> c\n</chat_messages>'
        )
        self.assertEqual(block, expected)

    def test_chat_that_runs_past_midnight_gets_a_tag_per_local_date(self) -> None:
        chat_messages = [chat_message_at(239, "late"), chat_message_at(240, "midnight"), chat_message_at(241, "early")]
        expected = (
            '<chat_messages date="2026-12-19">\n23:59:00 Viewer1: late\n</chat_messages>\n'
            '<chat_messages date="2026-12-20">\n00:00:00 Viewer1: midnight\n00:01:00 Viewer1: early\n</chat_messages>'
        )
        self.assertEqual(render_chat_block(chat_messages, timezone(timedelta(hours=1))), expected)


class DigestRequestTests(unittest.TestCase):
    def test_is_the_chat_block_and_a_one_line_request(self) -> None:
        request = digest_request([chat_message_at(1, "hi")], _ONE_HOUR_AHEAD)
        chat_block = '<chat_messages date="2026-12-19">\n20:01:00 Viewer1: hi\n</chat_messages>'
        self.assertEqual(request, f"{chat_block}\nWrite the digest of the chat above.")
