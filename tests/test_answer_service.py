import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, Mock

import msgspec

from chat_samples import VIEWER1, VIEWER9, chat_line
from wyndis_ai.answer.community_prompt import ChannelSegments, CommunityPromptComposer
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.log import AnswerLog, AnswerRecord, ModelResponse
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.nightbot import Nightbot, NightbotError
from wyndis_ai.client.twitch import Stream, Twitch
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.segments import Segments
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatMessage, parse_chat_line
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.sources.reader import Sources
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.folder import State
from wyndis_ai.streams.community import CommunityStreams
from wyndis_ai.streams.watch import StreamWatch

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"
_ARCHIVE = "https://archive.example/summary.txt"


def _response(text: str) -> ClaudeResponse:
    return ClaudeResponse(text, "claude-opus-5-5", "end_turn", 40, 900, 0, 25)


class AnswerServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        state = State(Path(temp.name))
        (state.root / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (state.root / "alice.md").write_text("Sister streams at twitch.tv/bob.", "utf-8")
        self.alice = Channel("alice", "https://www.twitch.tv/alice_tv")
        community = Community("friends", [self.alice], ["alice.md"], reference_files=[_ARCHIVE])
        segments = Segments(state.folder("chat"), parse_chat_line)
        self.chat = segments.start_segment(datetime.now(UTC) - timedelta(hours=1)).file
        self.web_mirror = WebMirror(state.folder("web-mirror"))
        speech_segments = Segments(state.folder("speech"), SpeechEntry.parse)
        prompt_composer = CommunityPromptComposer(
            config=AnswerConfig("instructions.md"),
            community=community,
            channel_segments=[ChannelSegments(self.alice, segments, speech_segments)],
            notes=Notes(state.folder("notes"), UTC, 1000),
            sources=Sources(state, self.web_mirror),
        )
        self.send_message = AsyncMock(return_value=_response("  /me says:\nthey are on Mirage, see evil.example/x  "))
        self.post_chat_message = AsyncMock()
        self.log = AnswerLog(state.folder("answers"))
        claude = cast(Claude, SimpleNamespace(send_message=self.send_message))
        self.cache_keeper = Mock(spec=CacheKeeper)
        self.stream_watch = StreamWatch(self.alice, cast(Twitch, SimpleNamespace()))
        self.service = AnswerService(
            community=community,
            streams=CommunityStreams([self.stream_watch]),
            prompt_composer=prompt_composer,
            claude=claude,
            cache_keeper=self.cache_keeper,
            nightbot=cast(Nightbot, SimpleNamespace(post_chat_message=self.post_chat_message)),
            answer_log=self.log,
            max_answers_per_day=3,
        )

    def add_chat(self, text: str) -> None:
        microseconds = (datetime.now(UTC) - timedelta(seconds=1) - _EPOCH) // timedelta(microseconds=1)
        with self.chat.open("ab") as chat:
            chat.write(chat_line(ChatMessage(microseconds, VIEWER1, text, text)))

    async def ask(self) -> None:
        await self.service.answer(self.alice, VIEWER9, "what map is this?", _RESPONSE_URL)

    def records(self) -> list[AnswerRecord]:
        files = sorted(self.log.root.glob("*.jsonl")) if self.log.root.exists() else []
        lines = [line for file in files for line in file.read_bytes().splitlines()]
        return [msgspec.json.decode(line, type=AnswerRecord) for line in lines]

    async def test_sends_the_prompt_and_posts_the_sanitised_answer_to_the_response_url(self) -> None:
        self.add_chat("gl today")
        await self.ask()
        assert self.send_message.await_args
        sent = self.send_message.await_args.kwargs
        its_channels = "Channels: twitch.tv/alice_tv. Local time: UTC."
        self.assertEqual(sent["system_blocks"], ["INSTRUCTIONS", "Sister streams at twitch.tv/bob.", its_channels])
        self.assertIn("Viewer1: gl today", sent["cached_user_blocks"][0])
        self.assertIn("Viewer9: what map is this?", sent["uncached_user_block"])
        self.post_chat_message.assert_awaited_once_with(_RESPONSE_URL, "me says: they are on Mirage, see")

    async def test_the_prompt_says_what_the_stream_watch_knows_when_the_question_is_asked(self) -> None:
        await self.ask()
        self.stream_watch.state = Stream("road to level 10", "Counter-Strike", datetime.now(UTC))
        await self.ask()
        before, after = [call.kwargs["uncached_user_block"] for call in self.send_message.await_args_list]
        self.assertIn("Stream of twitch.tv/alice_tv: unknown\n", before)
        self.assertIn('category Counter-Strike, title "road to level 10"\n', after)

    async def test_links_from_the_system_blocks_may_be_posted(self) -> None:
        self.send_message.return_value = _response("She is at twitch.tv/bob right now.")
        await self.ask()
        self.post_chat_message.assert_awaited_once_with(_RESPONSE_URL, "She is at twitch.tv/bob right now.")

    async def test_a_link_is_kept_when_a_reference_contains_it(self) -> None:
        self.send_message.return_value = _response("Results: stats.example/alpha today.")
        await self.ask()
        self.web_mirror.save(_ARCHIVE, "2023-09-28 Alpha 2-1 Beta stats.example/alpha")
        await self.ask()
        posted = [call.args[1] for call in self.post_chat_message.await_args_list]
        self.assertEqual(posted, ["Results: today.", "Results: stats.example/alpha today."])

    async def test_records_the_question_the_response_and_what_was_posted(self) -> None:
        await self.ask()
        (record,) = self.records()
        self.assertEqual((record.channel, record.asker, record.question), ("alice", VIEWER9, "what map is this?"))
        text = "  /me says:\nthey are on Mirage, see evil.example/x  "
        self.assertEqual(record.response, ModelResponse(text, "claude-opus-5-5", "end_turn", 40, 900, 0, 25))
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
        self.send_message.return_value = _response(" / evil.example/x ")
        await self.ask()
        self.post_chat_message.assert_not_awaited()
        self.assertEqual([(record.chat_message, record.error) for record in self.records()], [("", None)])

    async def test_the_blocks_of_an_answered_prompt_are_handed_to_the_cache_keeper(self) -> None:
        self.add_chat("gl today")
        await self.ask()
        assert self.send_message.await_args
        sent = self.send_message.await_args.kwargs
        self.cache_keeper.keep.assert_called_once_with(
            sent["system_blocks"], sent["cached_user_blocks"], self.records()[0].asked_at
        )

    async def test_a_failed_model_call_posts_nothing_and_is_recorded(self) -> None:
        self.send_message.side_effect = ClaudeError("overloaded")
        with self.assertLogs("wyndis_ai.answer.service", "WARNING"):
            await self.ask()
        self.post_chat_message.assert_not_awaited()
        self.assertEqual([(record.response, record.error) for record in self.records()], [(None, "overloaded")])
        self.cache_keeper.keep.assert_not_called()

    async def test_a_failed_post_is_recorded_with_the_message_that_was_not_posted(self) -> None:
        self.post_chat_message.side_effect = NightbotError("429 Too Many Requests")
        with self.assertLogs("wyndis_ai.answer.service", "WARNING"):
            await self.ask()
        (record,) = self.records()
        self.assertEqual(
            (record.chat_message, record.error), ("me says: they are on Mirage, see", "429 Too Many Requests")
        )

    async def test_stops_answering_once_the_daily_limit_is_reached(self) -> None:
        for _ in range(3):
            await self.ask()
        with self.assertLogs("wyndis_ai.answer.service", "WARNING"):
            await self.ask()
        self.assertEqual(self.send_message.await_count, 3)
        self.assertEqual(len(self.records()), 3)

    async def test_the_daily_limit_is_shared_with_the_services_of_other_communities(self) -> None:
        for _ in range(3):
            await self.ask()
        bob = Channel("bob", "https://www.twitch.tv/bob_tv")
        others = Community("others", [bob], ["bob.md"])
        service_of_bob = replace(self.service, community=others, answer_log=AnswerLog(self.log.folder))
        with self.assertLogs("wyndis_ai.answer.service", "WARNING"):
            await service_of_bob.answer(bob, VIEWER9, "what map is this?", _RESPONSE_URL)
        self.assertEqual(self.send_message.await_count, 3)
