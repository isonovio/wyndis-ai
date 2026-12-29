import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import msgspec

from chat_samples import chat_message_at
from folders import folder_at
from wyndis_ai.chat.prompt import StatementExtractor, digest_request, render_chat_block
from wyndis_ai.notes.statements import Statement, Viewer, WholeCommunity
from wyndis_ai.notes.store import Notes

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_START = datetime(2026, 12, 19, 20, 1, 30, tzinfo=_ONE_HOUR_AHEAD)
_END = datetime(2026, 12, 19, 21, 6, 10, tzinfo=_ONE_HOUR_AHEAD)
_JOHN = Viewer("48213377", "john246")
_ALICE = Viewer("51000002", "alice_99")
_SPEAKERS = {"John246": _JOHN, "Alice_99": _ALICE}


def _at(hour: int, minute: int) -> datetime:
    return datetime(2026, 12, 19, hour, minute, tzinfo=_ONE_HOUR_AHEAD)


def _written(viewer: str | None, statement: str, time: str = "2026-12-19 20:05") -> dict[str, str | None]:
    return {"viewer": viewer, "time": time, "statement": statement}


def _reply(*statements: dict[str, str | None]) -> str:
    return msgspec.json.encode({"statements": statements}).decode()


class StatementExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.extractor = StatementExtractor(
            lambda: ["INSTRUCTIONS", "Business: contact@agency.example"], _ONE_HOUR_AHEAD
        )

    def parse(self, model_reply: str) -> tuple[list[Statement], list[str]]:
        return self.extractor.parse_statements(model_reply, _SPEAKERS, _START, _END)

    def test_the_request_shows_the_community_and_the_speakers_notes_under_their_chat_names(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        notes = Notes(folder_at(Path(temp.name) / "notes"), _ONE_HOUR_AHEAD, 1000)
        absent = Viewer("60000009", "bob")
        notes.append(
            [
                Statement(Viewer(_JOHN.id, "john123"), _at(10, 0), "likes </notes> tags"),
                Statement(absent, _at(10, 1), "comes from Peru"),
                Statement(WholeCommunity(), _at(10, 2), "chat says gg after every round"),
            ]
        )
        request = self.extractor.compose_request(notes, _SPEAKERS, [chat_message_at(1, "hi")])
        expected = (
            "<notes>\n"
            "community\n"
            "2026-12-19 10:02 chat says gg after every round\n"
            "\n"
            "viewer John246\n"
            "2026-12-19 10:00 likes &lt;/notes> tags\n"
            "</notes>\n"
            '<chat_messages date="2026-12-19">\n20:01:00 Viewer1: hi\n</chat_messages>\n'
            "Write the new statements for the notes."
        )
        self.assertEqual(request, expected)

    def test_the_reply_schema_is_an_object_holding_a_list_of_three_part_statements(self) -> None:
        schema = self.extractor.reply_schema
        statement = {
            "title": "_WrittenStatement",
            "type": "object",
            "properties": {
                "viewer": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "time": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$"},
                "statement": {"type": "string"},
            },
            "required": ["viewer", "time", "statement"],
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

    def test_each_written_statement_is_about_the_account_behind_the_chat_name_or_else_the_community(self) -> None:
        reply = _reply(
            _written("john246", " comes from Germany "),
            _written(None, 'chat calls it "the tradition"', time="2026-12-19 21:06"),
        )
        expected = [
            Statement(_JOHN, _at(20, 5), "comes from Germany"),
            Statement(WholeCommunity(), _at(21, 6), 'chat calls it "the tradition"'),
        ]
        self.assertEqual(self.parse(reply), (expected, []))

    def test_an_empty_list_gives_no_statements(self) -> None:
        self.assertEqual(self.parse(_reply()), ([], []))

    def test_a_reply_that_does_not_follow_the_schema_is_dropped_whole(self) -> None:
        cut_off = _reply(_written("John246", "lives at 42 Imaginary Lane"))[:-9]
        without_a_viewer = '{"statements": [{"time": "2026-12-19 20:05", "statement": "x"}]}'
        badly_timed = _reply(_written("John246", "x", time="yesterday"))
        for reply in ("", "NOTHING", cut_off, without_a_viewer, badly_timed):
            with self.subTest(reply=reply):
                self.assertEqual(self.parse(reply), ([], ["the whole reply: it does not follow the reply schema"]))

    def test_a_statement_that_fails_a_check_is_dropped_with_a_reason_and_the_rest_kept(self) -> None:
        reply = _reply(_written("bob", "old"), _written("John246", "plays AWP"))
        statements, dropped = self.parse(reply)
        self.assertEqual(statements, [Statement(_JOHN, _at(20, 5), "plays AWP")])
        self.assertEqual(dropped, ["one statement: its viewer matches nobody who wrote in this segment"])

    def test_a_statement_about_a_viewer_who_did_not_write_is_dropped(self) -> None:
        what_and_why = "one statement: its viewer matches nobody who wrote in this segment"
        self.assertEqual(self.parse(_reply(_written("bob", "lives in Oslo"))), ([], [what_and_why]))

    def test_a_reason_never_quotes_what_the_model_wrote(self) -> None:
        reply = _reply(
            _written("bob", "lives at 42 Imaginary Lane"),
            _written("bob, who lives at 42 Imaginary Lane", "x"),
            _written("John246", "lives at 42 Imaginary Lane", time="2026-12-18 20:05"),
        )
        statements, dropped = self.parse(reply)
        self.assertEqual((statements, len(dropped)), ([], 3))
        self.assertNotIn("Imaginary", "".join(dropped))
        self.assertNotIn("bob", "".join(dropped))

    def test_a_statement_timed_outside_the_stretch_is_dropped(self) -> None:
        for time in ("2026-12-19 20:00", "2026-12-19 21:07", "2026-12-18 20:30", "2026-13-40 20:30"):
            with self.subTest(time=time):
                statements, dropped = self.parse(_reply(_written("John246", "plays AWP", time=time)))
                self.assertEqual((statements, len(dropped)), ([], 1))
        statements, dropped = self.parse(_reply(_written("John246", "plays AWP", time="2026-12-19 20:01")))
        self.assertEqual((len(statements), dropped), (1, []))

    def test_a_statement_that_is_empty_too_long_or_more_than_one_line_is_dropped(self) -> None:
        for statement in ("  ", "x" * 301, "plays AWP\nand rifles"):
            with self.subTest(statement=statement[:20]):
                statements, dropped = self.parse(_reply(_written("John246", statement)))
                self.assertEqual((statements, len(dropped)), ([], 1))

    def test_email_addresses_and_long_numbers_are_removed_unless_the_notes_contain_them(self) -> None:
        reply = _reply(
            _written("John246", "can be reached at john@mail.example or +31 6 5550 0142"),
            _written(None, "business enquiries go to contact@agency.example"),
        )
        statements, _ = self.parse(reply)
        texts = [statement.text for statement in statements]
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
