import asyncio
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

from chat_samples import chat_line
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.consolidation import ChatConsolidator
from wyndis_ai.chat.digest import DigestComposer
from wyndis_ai.chat.messages import Author, ChatMessage
from wyndis_ai.chat.segments import Segment, Segments
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.client.streamlink import StreamlinkError

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_URL = "https://www.twitch.tv/alice"
_ROOM_STATE = b'{"message_type": "room_state", "channel_id": "100000001"}\n'


def _minutes_ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


def _message_from(minutes_ago: float) -> ChatMessage:
    microseconds = (_minutes_ago(minutes_ago) - _EPOCH) // timedelta(microseconds=1)
    return ChatMessage(microseconds, Author("Viewer1"), "13-9 gg")


def _reply(text: str, stop_reason: str = "end_turn") -> ClaudeResponse:
    return ClaudeResponse(text, "claude-opus-5-5", stop_reason, 40, 0, 0, 25)


class ChatConsolidatorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(Path(temp.name) / "alice")
        self.send_message = AsyncMock(return_value=_reply("SUMMARY"))
        self.is_streaming = AsyncMock(return_value=False)
        patcher = patch("wyndis_ai.chat.consolidation.streamlink.is_streaming", self.is_streaming)
        patcher.start()
        self.addCleanup(patcher.stop)

    def consolidator(self, seconds_between_checks: float = 3600) -> ChatConsolidator:
        return ChatConsolidator(
            channel_url=_URL,
            segments=self.segments,
            capture=ChatCapture(_URL, self.segments, 0.01),
            claude=cast(Claude, SimpleNamespace(send_message=self.send_message)),
            digest_composer=DigestComposer("INSTRUCTIONS", ["NOTES"], UTC),
            seconds_between_checks=seconds_between_checks,
            quiet_period=timedelta(minutes=5),
        )

    def segment(self, started_minutes_ago: float, *message_minutes_ago: float) -> Segment:
        segment = self.segments.start_segment(_minutes_ago(started_minutes_ago))
        lines = [chat_line(_message_from(minutes)) for minutes in message_minutes_ago]
        segment.chat.write_bytes(_ROOM_STATE + b"".join(lines))
        return segment

    def all_segments(self) -> list[Segment]:
        return self.segments.before(datetime.now(UTC))

    async def test_closes_and_digests_a_segment_once_chat_is_quiet_and_the_channel_is_not_streaming(self) -> None:
        quiet = self.segment(60, 30, 10)
        await self.consolidator().consolidate_once()
        self.assertEqual(len(self.all_segments()), 2)
        self.assertTrue(quiet.digest_file.read_text("utf-8").endswith("\nSUMMARY\n"))
        self.is_streaming.assert_awaited_once_with(_URL)
        self.send_message.assert_awaited_once()

    async def test_keeps_the_segment_open_while_the_channel_is_streaming(self) -> None:
        self.is_streaming.return_value = True
        quiet = self.segment(60, 30, 10)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.all_segments(), [quiet])
        self.send_message.assert_not_awaited()

    async def test_keeps_the_segment_open_when_the_streaming_status_is_unknown(self) -> None:
        self.is_streaming.side_effect = StreamlinkError("Unable to open URL")
        quiet = self.segment(60, 30, 10)
        with self.assertLogs("wyndis_ai.chat.consolidation", "WARNING"):
            await self.consolidator().consolidate_once()
        self.assertEqual(self.all_segments(), [quiet])

    async def test_keeps_the_segment_open_while_chat_is_active_without_asking_streamlink(self) -> None:
        active = self.segment(60, 30, 1)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.all_segments(), [active])
        self.is_streaming.assert_not_awaited()

    async def test_keeps_a_segment_without_chat_messages_open_without_asking_streamlink(self) -> None:
        empty = self.segment(60)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.all_segments(), [empty])
        self.is_streaming.assert_not_awaited()

    async def test_digests_every_closed_segment_that_has_no_digest(self) -> None:
        digested = self.segment(180, 170)
        digested.save_digest("EARLIER")
        first, second, active = self.segment(120, 110), self.segment(60, 50), self.segment(20, 1)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.send_message.await_count, 2)
        self.assertEqual(digested.digest_file.read_text("utf-8"), "EARLIER")
        self.assertTrue(first.digest_file.exists() and second.digest_file.exists())
        self.assertFalse(active.digest_file.exists())

    async def test_a_failed_digest_is_left_for_the_next_check(self) -> None:
        closed = self.segment(120, 110)
        self.segment(20, 1)
        self.send_message.side_effect = ClaudeError("overloaded")
        with self.assertLogs("wyndis_ai.chat.consolidation", "WARNING"):
            await self.consolidator().consolidate_once()
        self.assertFalse(closed.digest_file.exists())
        self.send_message.side_effect = None
        await self.consolidator().consolidate_once()
        self.assertTrue(closed.digest_file.exists())

    async def test_a_closed_segment_without_chat_gets_an_empty_digest_without_asking_the_model(self) -> None:
        closed = self.segment(120)
        self.segment(20, 1)
        await self.consolidator().consolidate_once()
        self.assertEqual(closed.digest_file.read_text("utf-8"), "")
        self.send_message.assert_not_awaited()

    async def test_a_reply_of_nothing_saves_an_empty_digest(self) -> None:
        self.send_message.return_value = _reply("NOTHING")
        closed = self.segment(120, 110)
        self.segment(20, 1)
        await self.consolidator().consolidate_once()
        self.assertEqual(closed.digest_file.read_text("utf-8"), "")
        self.assertEqual(self.segments.chat_digests(datetime.now(UTC)), [])

    async def test_a_digest_that_did_not_end_normally_is_saved_with_a_warning(self) -> None:
        self.send_message.return_value = _reply("PARTIAL", stop_reason="max_tokens")
        closed = self.segment(120, 110)
        self.segment(20, 1)
        with self.assertLogs("wyndis_ai.chat.consolidation", "WARNING"):
            await self.consolidator().consolidate_once()
        self.assertTrue(closed.digest_file.read_text("utf-8").endswith("\nPARTIAL\n"))

    async def test_keeps_consolidating_on_its_interval(self) -> None:
        closed = self.segment(120, 110)
        self.segment(20, 1)
        task = asyncio.create_task(self.consolidator(seconds_between_checks=0.01).keep_consolidating())
        async with asyncio.timeout(10):
            while not closed.digest_file.exists():
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
