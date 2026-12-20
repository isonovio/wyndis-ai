import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import msgspec

from chat_samples import chat_message_at
from wyndis_ai.chat.messages import Author, ChatMessage, render_chat_block

_FIXTURE = Path(__file__).parent / "fixtures" / "chat.jsonl"


class ChatMessageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.room_state, self.emotes, self.plain = _FIXTURE.read_bytes().splitlines()

    def test_skips_lines_that_are_not_text_messages(self) -> None:
        self.assertIsNone(ChatMessage.parse(self.room_state))

    def test_parses_text_message_and_ignores_other_fields(self) -> None:
        message = ChatMessage.parse(self.emotes)
        self.assertEqual(
            message,
            ChatMessage(1797671750847000, Author("200000001", "viewer1", "Viewer1"), "LUL LUL LUL LUL LUL LUL LUL"),
        )

    def test_decodes_escaped_unicode(self) -> None:
        message = ChatMessage.parse(self.plain)
        assert message
        self.assertEqual(message.message, "Keep it up 💪🏻💪🏻")

    def test_timestamp_is_microseconds_since_epoch(self) -> None:
        message = ChatMessage(1797671750847000, Author("200000001", "viewer1", "Viewer1"), "hi")
        self.assertEqual(message.at, datetime(2026, 12, 19, 9, 15, 50, 847000, tzinfo=UTC))

    def test_renders_in_the_given_timezone(self) -> None:
        message = ChatMessage(1797671750847000, Author("200000001", "viewer1", "Viewer1"), "hi")
        self.assertEqual(message.render(UTC), "09:15:50 Viewer1: hi")
        self.assertEqual(message.render(timezone(timedelta(hours=1))), "10:15:50 Viewer1: hi")

    def test_every_unreadable_line_raises_a_decode_error(self) -> None:
        missing_fields = b'{"message_type": "text_message", "timestamp": 1797671750847000}'
        for line in (missing_fields, b"{}", b"[1]", b'{"message_type": "text_mes', b""):
            with self.subTest(line=line), self.assertRaises(msgspec.DecodeError):
                ChatMessage.parse(line)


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
