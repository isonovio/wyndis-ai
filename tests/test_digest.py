import unittest
from collections.abc import Sequence
from datetime import timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from chat_samples import chat_message_at
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.journal.consolidation import NotRememberedYet
from wyndis_ai.journal.digest import DigestWriter
from wyndis_ai.records.chat import ChatMessage

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_LOGGER = "wyndis_ai.journal.request"
_SEGMENT_FILE = Path("segments/20261219T190000Z.jsonl")
_CHAT_MESSAGES = [chat_message_at(1, "gl today"), chat_message_at(66, "13-9 gg")]


class DigestWriterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.system_blocks = ["INSTRUCTIONS", "CHANNEL NOTES"]
        self.send_message = AsyncMock()
        claude = cast(Claude, SimpleNamespace(send_message=self.send_message))
        self.writer = DigestWriter(claude, lambda: self.system_blocks, _ONE_HOUR_AHEAD)

    async def digest(
        self, reply: str, chat_messages: Sequence[ChatMessage] = _CHAT_MESSAGES, stop_reason: str = "end_turn"
    ) -> str:
        self.send_message.return_value = ClaudeResponse(reply, "claude-opus-5-5", stop_reason, 40, 0, 0, 25)
        return await self.writer.write_digest(_SEGMENT_FILE, chat_messages, "REQUEST")

    async def test_sends_the_request_under_the_system_blocks_without_caching_it(self) -> None:
        await self.digest("SUMMARY")
        self.send_message.assert_awaited_once_with(
            system_blocks=self.system_blocks, cached_user_blocks=[], uncached_user_block="REQUEST", reply_schema=None
        )

    async def test_digest_is_the_local_period_followed_by_the_model_reply(self) -> None:
        digest = await self.digest("\nPlayed FACEIT, chat called it 13-9.\n")
        self.assertEqual(digest, "2026-12-19 20:01 to 21:06\nPlayed FACEIT, chat called it 13-9.\n")

    async def test_a_period_that_ends_on_another_day_shows_both_dates(self) -> None:
        digest = await self.digest("Long night.", [chat_message_at(1, "start"), chat_message_at(301, "end")])
        self.assertEqual(digest, "2026-12-19 20:01 to 2026-12-20 01:01\nLong night.\n")

    async def test_email_addresses_and_long_numbers_are_removed_unless_the_notes_contain_them(self) -> None:
        self.system_blocks = ["INSTRUCTIONS", "Business: contact@agency.example"]
        reply = "20:05 A viewer posted dave@mail.example and +31 6 5550 0142; a mod posted contact@agency.example."
        expected = "20:05 A viewer posted [removed] and [removed]; a mod posted contact@agency.example."
        self.assertEqual(await self.digest(reply), f"2026-12-19 20:01 to 21:06\n{expected}\n")

    async def test_blank_lines_in_the_reply_are_dropped_so_the_digest_stays_one_entry(self) -> None:
        digest = await self.digest("20:05 First.\n\n  \n 20:40 Second. \n")
        self.assertEqual(digest, "2026-12-19 20:01 to 21:06\n20:05 First.\n20:40 Second.\n")

    async def test_a_reply_of_nothing_gives_an_empty_digest(self) -> None:
        for reply in ("NOTHING", " nothing.\n", ""):
            with self.subTest(reply=reply):
                self.assertEqual(await self.digest(reply), "")

    async def test_a_failed_request_is_raised_as_not_remembered_yet(self) -> None:
        self.send_message.side_effect = ClaudeError("overloaded")
        with self.assertRaisesRegex(NotRememberedYet, "overloaded"):
            await self.digest("SUMMARY")

    async def test_a_reply_that_did_not_end_normally_is_used_as_it_is_with_a_warning(self) -> None:
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            digest = await self.digest("PARTIAL", stop_reason="max_tokens")
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{_SEGMENT_FILE}: a reply ended with max_tokens"])
        self.assertEqual(digest, "2026-12-19 20:01 to 21:06\nPARTIAL\n")
