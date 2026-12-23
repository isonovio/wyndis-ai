import tempfile
import unittest
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import msgspec

from chat_samples import chat_line, deletion_at, deletion_line, minute_after_start
from folders import folder_at
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.chat.prompt import StatementExtractor
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.journal.consolidation import NotRememberedYet
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.notes.statements import Topic, Viewer
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry, ChatMessage, parse_chat_line

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_LOGGER = "wyndis_ai.chat.memory"
_JOHN = TwitchUser("48213377", "john123", "John123")
_JOHN_RENAMED = TwitchUser("48213377", "john246", "John246")
_ALICE = TwitchUser("51000002", "alice", "Alice")


def _reply(text: str, stop_reason: str = "end_turn") -> ClaudeResponse:
    return ClaudeResponse(text, "claude-opus-5-5", stop_reason, 40, 0, 0, 25)


def _statements(*written: tuple[str, str, str, str]) -> ClaudeResponse:
    statements = [dict(zip(("kind", "name", "time", "statement"), parts, strict=True)) for parts in written]
    return _reply(msgspec.json.encode({"statements": statements}).decode())


def _message(minute: int, author: TwitchUser, text: str) -> ChatMessage:
    return ChatMessage(
        (minute_after_start(minute) - _EPOCH) // timedelta(microseconds=1), author, text, f"{minute}:{text}"
    )


class ChatMemoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(folder_at(Path(temp.name) / "chat" / "demo"), parse_chat_line)
        self.notes = Notes(folder_at(Path(temp.name) / "notes" / "demo"), UTC)
        self.send_message = AsyncMock(side_effect=[_reply("SUMMARY"), _statements()])
        self.memory = ChatMemory(
            notes=self.notes,
            claude=cast(Claude, SimpleNamespace(send_message=self.send_message)),
            digest_composer=DigestComposer("DIGEST INSTRUCTIONS", lambda: ["CHANNEL NOTES"], UTC),
            statement_extractor=StatementExtractor("NOTES INSTRUCTIONS", lambda: ["CHANNEL NOTES"], UTC),
        )

    def closed_segment(self, minute: int, *chat_messages: ChatMessage) -> Segment[ChatEntry]:
        segment = self.segments.start_segment(minute_after_start(minute))
        segment.file.write_bytes(b"".join(chat_line(message) for message in chat_messages))
        return segment

    def sent(self, call: int) -> Mapping[str, object]:
        return self.send_message.await_args_list[call].kwargs

    async def test_files_the_statements_and_returns_the_digest_entry(self) -> None:
        segment = self.closed_segment(0, _message(1, _JOHN, "hi from Germany"), _message(66, _ALICE, "13-9 gg"))
        statements = _statements(
            ("viewer", "John123", "2026-12-19 19:01", "comes from Germany"),
            ("topic", "results", "2026-12-19 20:06", "x"),
        )
        self.send_message.side_effect = [_reply("Chat called it 13-9."), statements]
        entry = await self.memory.remember(segment)
        self.assertEqual(entry, "2026-12-19 19:01 to 20:06\nChat called it 13-9.\n")
        self.assertEqual(self.notes.read(Viewer("48213377", "john123")), "2026-12-19 19:01 comes from Germany")
        self.assertEqual(self.notes.read(Topic("results")), "2026-12-19 20:06 x")

    async def test_asks_for_the_digest_as_text_and_then_for_the_statements_under_their_schema(self) -> None:
        await self.memory.remember(self.closed_segment(0, _message(1, _JOHN, "hi")))
        self.assertEqual(self.send_message.await_count, 2)
        self.assertEqual(self.sent(0)["system_blocks"], ["DIGEST INSTRUCTIONS", "CHANNEL NOTES"])
        self.assertEqual(self.sent(1)["system_blocks"], ["NOTES INSTRUCTIONS", "CHANNEL NOTES"])
        chat_block = '<chat_messages date="2026-12-19">\n19:01:00 John123: hi\n</chat_messages>'
        self.assertEqual(self.sent(0)["uncached_user_block"], f"{chat_block}\nWrite the digest of the chat above.")
        self.assertIn(chat_block, cast(str, self.sent(1)["uncached_user_block"]))
        self.assertEqual((self.sent(0)["cached_user_blocks"], self.sent(1)["cached_user_blocks"]), ([], []))
        self.assertIsNone(self.sent(0)["reply_schema"])
        self.assertEqual(self.sent(1)["reply_schema"], self.memory.statement_extractor.reply_schema)

    async def test_a_viewer_under_a_new_name_is_shown_their_notes_and_keeps_their_file(self) -> None:
        first = self.closed_segment(0, _message(1, _JOHN, "hi from Germany"))
        germany = _statements(("viewer", "John123", "2026-12-19 19:01", "comes from Germany"))
        self.send_message.side_effect = [_reply("NOTHING"), germany]
        await self.memory.remember(first)
        second = self.closed_segment(60, _message(61, _JOHN_RENAMED, "I main AWP"))
        self.send_message.side_effect = [
            _reply("NOTHING"),
            _statements(("viewer", "John246", "2026-12-19 20:01", "mains AWP")),
        ]
        await self.memory.remember(second)
        request = cast(str, self.sent(3)["uncached_user_block"])
        self.assertIn(
            "viewer John246\n2026-12-19 19:01 comes from Germany\n2026-12-19 20:01 now goes by john246", request
        )
        lines = [
            "2026-12-19 19:01 comes from Germany",
            "2026-12-19 20:01 now goes by john246",
            "2026-12-19 20:01 mains AWP",
        ]
        self.assertEqual(self.notes.read(Viewer("48213377", "john246")).splitlines(), lines)
        self.assertEqual([file.name for file in (self.notes.root / "viewers").iterdir()], ["john123-48213377.md"])

    async def test_a_statement_about_someone_who_did_not_write_is_not_filed(self) -> None:
        segment = self.closed_segment(0, _message(1, _ALICE, "john123 lives in Oslo"))
        about_john = _statements(("viewer", "John123", "2026-12-19 19:01", "lives in Oslo"))
        self.send_message.side_effect = [_reply("NOTHING"), about_john]
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            await self.memory.remember(segment)
        reason = "a statement is about an unknown viewer"
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{segment.file}: not filed: {reason}"])
        self.assertFalse(self.notes.root.exists())

    async def test_a_removed_message_reaches_neither_the_digest_nor_the_notes(self) -> None:
        secret = _message(1, _JOHN, "Alice lives at 5 Mill Lane")
        segment = self.closed_segment(0, secret, _message(2, _ALICE, "gg"))
        with segment.file.open("ab") as chat:
            chat.write(deletion_line(deletion_at(3, secret)))
        await self.memory.remember(segment)
        for call in (0, 1):
            request = cast(str, self.sent(call)["uncached_user_block"])
            self.assertIn("gg", request)
            self.assertNotIn("Mill Lane", request)
            self.assertNotIn("John123", request)

    async def test_a_segment_without_chat_has_an_empty_entry_without_asking_the_model(self) -> None:
        self.assertEqual(await self.memory.remember(self.closed_segment(0)), "")
        self.send_message.assert_not_awaited()

    async def test_replies_that_add_nothing_file_nothing_and_give_an_empty_entry(self) -> None:
        self.send_message.side_effect = [_reply("NOTHING"), _statements()]
        self.assertEqual(await self.memory.remember(self.closed_segment(0, _message(1, _JOHN, "hi"))), "")
        self.assertFalse(self.notes.root.exists())

    async def test_when_either_request_fails_nothing_is_filed_and_it_is_not_remembered_yet(self) -> None:
        segment = self.closed_segment(0, _message(1, _JOHN, "hi from Germany"))
        germany = _statements(("viewer", "John123", "2026-12-19 19:01", "comes from Germany"))
        for replies in ([ClaudeError("overloaded")], [_reply("SUMMARY"), ClaudeError("overloaded")]):
            self.send_message.side_effect = replies
            with self.subTest(replies=len(replies)), self.assertRaisesRegex(NotRememberedYet, "overloaded"):
                await self.memory.remember(segment)
            self.assertFalse(self.notes.root.exists())
        self.send_message.side_effect = [_reply("SUMMARY"), germany]
        self.assertEqual(await self.memory.remember(segment), "2026-12-19 19:01 to 19:01\nSUMMARY\n")
        self.assertTrue(self.notes.root.exists())

    async def test_a_digest_that_did_not_end_normally_is_used_as_it_is_with_a_warning(self) -> None:
        self.send_message.side_effect = [_reply("PARTIAL", stop_reason="max_tokens"), _statements()]
        segment = self.closed_segment(0, _message(1, _JOHN, "hi"))
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            entry = await self.memory.remember(segment)
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{segment.file}: a reply ended with max_tokens"])
        self.assertEqual(entry, "2026-12-19 19:01 to 19:01\nPARTIAL\n")

    async def test_statements_that_were_cut_off_are_dropped_and_the_entry_is_still_returned(self) -> None:
        cut_off = _reply('{"statements": [{"kind": "viewer", "name": "John1', stop_reason="max_tokens")
        self.send_message.side_effect = [_reply("SUMMARY"), cut_off]
        with self.assertLogs() as logs:
            entry = await self.memory.remember(self.closed_segment(0, _message(1, _JOHN, "hi")))
        self.assertEqual(len(logs.output), 2)
        self.assertFalse(self.notes.root.exists())
        self.assertEqual(entry, "2026-12-19 19:01 to 19:01\nSUMMARY\n")

    async def test_an_author_whose_id_is_not_in_twitch_form_gets_no_notes_and_stops_nothing(self) -> None:
        odd = msgspec.structs.replace(_JOHN, id="not-an-id")
        self.send_message.side_effect = [_reply("SUMMARY"), _statements(("viewer", "John123", "2026-12-19 19:01", "x"))]
        segment = self.closed_segment(0, _message(1, odd, "hi"), _message(2, odd, "gg"))
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            entry = await self.memory.remember(segment)
        (warning,) = logs.output
        self.assertIn(f"{segment.file}: not filed: a statement is about an unknown viewer", warning)
        self.assertFalse(self.notes.root.exists())
        self.assertEqual(entry, "2026-12-19 19:01 to 19:02\nSUMMARY\n")
