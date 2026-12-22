import json
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import msgspec

from chat_samples import VIEWER1
from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.records.chat import (
    BannedAuthor,
    ChatClearing,
    ChatMessage,
    MessageDeletion,
    ViewerBan,
    parse_chat_line,
    without_removed,
)

_FIXTURE = Path(__file__).parent / "fixtures" / "chat.jsonl"
_LATER = 1797671760000000
_VIEWER2 = TwitchUser("200000002", "viewer2", "Viewer2")
_HI = ChatMessage(1797671750847000, VIEWER1, "hi", "message-1")
_YO = ChatMessage(1797671751847000, _VIEWER2, "yo", "message-2")
_GG = ChatMessage(1797671752847000, VIEWER1, "gg", "message-3")


class ChatMessageTests(unittest.TestCase):
    def test_timestamp_is_microseconds_since_epoch(self) -> None:
        self.assertEqual(_HI.at, datetime(2026, 12, 19, 9, 15, 50, 847000, tzinfo=UTC))

    def test_renders_in_the_given_timezone(self) -> None:
        self.assertEqual(_HI.render(UTC), "09:15:50 Viewer1: hi")
        self.assertEqual(_HI.render(timezone(timedelta(hours=1))), "10:15:50 Viewer1: hi")


class ParseChatLineTests(unittest.TestCase):
    def test_parses_text_messages_and_skips_other_lines(self) -> None:
        room_state, emotes, plain = map(parse_chat_line, _FIXTURE.read_bytes().splitlines())
        message_id = "00000000-0000-4000-8000-000000000001"
        self.assertIsNone(room_state)
        self.assertEqual(emotes, ChatMessage(1797671750847000, VIEWER1, "LUL LUL LUL LUL LUL LUL LUL", message_id))
        assert isinstance(plain, ChatMessage)
        self.assertEqual(plain.message, "Keep it up 💪🏻💪🏻")

    def test_parses_each_way_a_moderator_removes_messages(self) -> None:
        deletion = {"message_type": "delete_message", "target_message_id": "message-1", "message": "hi"}
        ban = {"message_type": "ban_user", "author": {"target_id": "200000001"}, "banned_user": "viewer1"}
        for fields, expected in (
            ({**deletion, "author": {"name": "viewer1"}}, MessageDeletion(_LATER, "hi", "message-1")),
            ({**ban, "ban_type": "permanent"}, ViewerBan(_LATER, BannedAuthor("200000001"), "viewer1")),
            (
                {**ban, "ban_type": "timeout", "ban_duration": 600},
                ViewerBan(_LATER, BannedAuthor("200000001"), "viewer1"),
            ),
            ({"message_type": "clear_chat", "action_type": "clear_chat"}, ChatClearing(_LATER)),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(parse_chat_line(json.dumps({"timestamp": _LATER, **fields}).encode()), expected)

    def test_every_unreadable_line_raises_a_decode_error(self) -> None:
        missing_fields = b'{"message_type": "text_message", "timestamp": 1797671750847000}'
        no_target = b'{"message_type": "delete_message", "timestamp": 1797671750847000}'
        for line in (missing_fields, no_target, b"{}", b"[1]", b'{"message_type": "text_mes', b""):
            with self.subTest(line=line), self.assertRaises(msgspec.DecodeError):
                parse_chat_line(line)


class RemovalTests(unittest.TestCase):
    def test_renders_which_messages_were_removed(self) -> None:
        for removal, what in (
            (MessageDeletion(_LATER, "hi", "message-1"), 'the message "hi"'),
            (ViewerBan(_LATER, BannedAuthor("200000001"), "viewer1"), "every message by viewer1 before this"),
            (ChatClearing(_LATER), "every message before this"),
        ):
            with self.subTest(what):
                self.assertEqual(removal.render(UTC), f"09:16:00 [removed by a moderator] {what}")


class WithoutRemovedTests(unittest.TestCase):
    def test_a_removal_takes_out_only_what_was_written_before_it(self) -> None:
        for removal, left in (
            (MessageDeletion(_LATER, "hi", "message-1"), [_YO, _GG]),
            (MessageDeletion(_LATER, "hi", "unknown"), [_HI, _YO, _GG]),
            (ViewerBan(_LATER, BannedAuthor("200000001"), "viewer1"), [_YO, _GG]),
            (ChatClearing(_LATER), [_GG]),
        ):
            entries = [_HI, _YO, _GG, removal] if isinstance(removal, MessageDeletion) else [_HI, _YO, removal, _GG]
            with self.subTest(removal=removal):
                self.assertEqual(without_removed(entries), left)
