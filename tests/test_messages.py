import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import msgspec

from wyndis_ai.chat.messages import Author, ChatMessage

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
