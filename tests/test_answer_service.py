import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import msgspec

from chat_samples import chat_line
from wyndis_ai.answer_log import AnswerLog, AnswerRecord
from wyndis_ai.answering import AnswerService
from wyndis_ai.channel_prompt import ChannelPromptComposer
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.client.nightbot import Nightbot, NightbotError
from wyndis_ai.config import Channel, Config
from wyndis_ai.consolidation import ConsolidationConfig
from wyndis_ai.records import Author, ChatMessage
from wyndis_ai.segments import Segments

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"


def _response(text: str) -> ClaudeResponse:
    return ClaudeResponse(text, "claude-opus-5-5", "end_turn", 40, 900, 0, 25)


class AnswerServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (folder / "alice.md").write_text("Sister streams at twitch.tv/bob.", "utf-8")
        channel = Channel("alice", "https://www.twitch.tv/alice_tv", [str(folder / "alice.md")])
        config = Config(
            str(folder / "instructions.md"), [channel], ConsolidationConfig("digest.md"), str(folder / "data")
        )
        self.chat = Segments(config.chat_folder(channel)).start_segment(datetime.now(UTC) - timedelta(hours=1)).chat
        self.send_message = AsyncMock(return_value=_response("  /me says:\nthey are on Mirage, see evil.example  "))
        self.post_chat_message = AsyncMock()
        self.log = AnswerLog(config.answers_folder)
        self.service = AnswerService(
            prompt_composers={"alice": ChannelPromptComposer(config, channel)},
            claude=cast(Claude, SimpleNamespace(send_message=self.send_message)),
            nightbot=cast(Nightbot, SimpleNamespace(post_chat_message=self.post_chat_message)),
            answer_log=self.log,
            max_answers_per_day=3,
        )

    def add_chat(self, text: str) -> None:
        microseconds = (datetime.now(UTC) - timedelta(seconds=1) - _EPOCH) // timedelta(microseconds=1)
        with self.chat.open("ab") as chat:
            chat.write(chat_line(ChatMessage(microseconds, Author("Viewer1"), text)))

    async def ask(self) -> None:
        await self.service.answer("alice", "Viewer9", "what map is this?", _RESPONSE_URL)

    def records(self) -> list[AnswerRecord]:
        files = sorted(self.log.root.glob("*.jsonl")) if self.log.root.exists() else []
        lines = [line for file in files for line in file.read_bytes().splitlines()]
        return [msgspec.json.decode(line, type=AnswerRecord) for line in lines]

    async def test_sends_the_prompt_and_posts_the_sanitised_answer_to_the_response_url(self) -> None:
        self.add_chat("gl today")
        await self.ask()
        assert self.send_message.await_args
        sent = self.send_message.await_args.kwargs
        self.assertEqual(sent["system_blocks"], ["INSTRUCTIONS", "Sister streams at twitch.tv/bob."])
        self.assertIn("Viewer1: gl today", sent["cached_user_blocks"][0])
        self.assertIn("Viewer9: what map is this?", sent["uncached_user_block"])
        self.post_chat_message.assert_awaited_once_with(_RESPONSE_URL, "me says: they are on Mirage, see")

    async def test_links_from_the_system_blocks_may_be_posted(self) -> None:
        self.send_message.return_value = _response("She is at twitch.tv/bob right now.")
        await self.ask()
        self.post_chat_message.assert_awaited_once_with(_RESPONSE_URL, "She is at twitch.tv/bob right now.")

    async def test_records_the_question_the_response_and_what_was_posted(self) -> None:
        await self.ask()
        (record,) = self.records()
        self.assertEqual((record.channel, record.asker, record.question), ("alice", "Viewer9", "what map is this?"))
        self.assertEqual(record.response, self.send_message.return_value)
        self.assertEqual((record.chat_message, record.error), ("me says: they are on Mirage, see", None))

    async def test_chat_seen_by_an_earlier_question_stays_in_its_own_block(self) -> None:
        self.add_chat("one")
        await self.ask()
        self.add_chat("two")
        await self.ask()
        first, second = (call.kwargs["cached_user_blocks"] for call in self.send_message.await_args_list)
        self.assertEqual(second[:1], first)
        self.assertEqual(len(second), 2)

    async def test_an_answer_with_nothing_left_after_sanitising_is_not_posted(self) -> None:
        self.send_message.return_value = _response(" / evil.example ")
        await self.ask()
        self.post_chat_message.assert_not_awaited()
        self.assertEqual([(record.chat_message, record.error) for record in self.records()], [("", None)])

    async def test_a_failed_model_call_posts_nothing_and_is_recorded(self) -> None:
        self.send_message.side_effect = ClaudeError("overloaded")
        with self.assertLogs("wyndis_ai.answering", "WARNING"):
            await self.ask()
        self.post_chat_message.assert_not_awaited()
        self.assertEqual([(record.response, record.error) for record in self.records()], [(None, "overloaded")])

    async def test_a_failed_post_is_recorded_with_the_message_that_was_not_posted(self) -> None:
        self.post_chat_message.side_effect = NightbotError("429 Too Many Requests")
        with self.assertLogs("wyndis_ai.answering", "WARNING"):
            await self.ask()
        (record,) = self.records()
        self.assertEqual(
            (record.chat_message, record.error), ("me says: they are on Mirage, see", "429 Too Many Requests")
        )

    async def test_stops_answering_once_the_daily_limit_is_reached(self) -> None:
        for _ in range(3):
            await self.ask()
        with self.assertLogs("wyndis_ai.answering", "WARNING"):
            await self.ask()
        self.assertEqual(self.send_message.await_count, 3)
        self.assertEqual(len(self.records()), 3)
