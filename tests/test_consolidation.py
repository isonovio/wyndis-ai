import asyncio
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from chat_samples import chat_line
from wyndis_ai.chat.messages import Author, ChatMessage
from wyndis_ai.client.claude import ClaudeError
from wyndis_ai.journal.consolidation import Capture, ClosingRule, Consolidator, Memory
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.memory_lock import MemoryLock

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_ROOM_STATE = b'{"message_type": "room_state", "channel_id": "100000001"}\n'
_LOGGER = "wyndis_ai.journal.consolidation"


def _minutes_ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


def _message_from(minutes_ago: float) -> ChatMessage:
    microseconds = (_minutes_ago(minutes_ago) - _EPOCH) // timedelta(microseconds=1)
    return ChatMessage(microseconds, Author("200000001", "viewer1", "Viewer1"), "13-9 gg")


class ConsolidatorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(Path(temp.name) / "alice", ChatMessage.parse)
        self.memory_lock = MemoryLock(Path(temp.name) / ".memory.lock")
        self.remembered: list[Segment[ChatMessage]] = []
        self.remember = AsyncMock(side_effect=self.mark_as_digested)
        self.allows_closing = AsyncMock(return_value=False)
        self.switch_to_new_segment = AsyncMock(side_effect=self.start_segment_now)

    async def mark_as_digested(self, segment: Segment[ChatMessage]) -> None:
        self.remembered.append(segment)
        self.segments.record_digest_of(segment, "")

    async def start_segment_now(self) -> None:
        self.segments.start_segment(datetime.now(UTC))

    def consolidator(self, seconds_between_checks: float = 3600) -> Consolidator[ChatMessage]:
        return Consolidator(
            segments=self.segments,
            closing_rule=cast(ClosingRule[ChatMessage], SimpleNamespace(allows_closing=self.allows_closing)),
            capture=cast(Capture, SimpleNamespace(switch_to_new_segment=self.switch_to_new_segment)),
            memory=cast(Memory[ChatMessage], SimpleNamespace(remember=self.remember)),
            memory_lock=self.memory_lock,
            seconds_between_checks=seconds_between_checks,
        )

    def segment(self, started_minutes_ago: float, *message_minutes_ago: float) -> Segment[ChatMessage]:
        segment = self.segments.start_segment(_minutes_ago(started_minutes_ago))
        lines = [chat_line(_message_from(minutes)) for minutes in message_minutes_ago]
        segment.file.write_bytes(_ROOM_STATE + b"".join(lines))
        return segment

    def all_segments(self) -> list[Segment[ChatMessage]]:
        return self.segments.before(datetime.now(UTC))

    async def test_closes_and_remembers_the_newest_segment_when_the_rule_allows_closing(self) -> None:
        self.allows_closing.return_value = True
        newest = self.segment(60, 30, 10)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.all_segments()[:1], [newest])
        self.assertEqual(len(self.all_segments()), 2)
        self.assertEqual(self.remembered, [newest])

    async def test_asks_the_rule_with_the_entries_of_the_newest_segment_and_the_current_time(self) -> None:
        self.segment(120, 110)
        earlier, later = _message_from(30), _message_from(10)
        self.segments.start_segment(_minutes_ago(60)).file.write_bytes(chat_line(earlier) + chat_line(later))
        await self.consolidator().consolidate_once()
        assert self.allows_closing.await_args
        entries, now = self.allows_closing.await_args.args
        self.assertEqual(entries, [earlier, later])
        self.assertLess(datetime.now(UTC) - now, timedelta(minutes=1))

    async def test_keeps_the_newest_segment_open_when_the_rule_does_not_allow_closing(self) -> None:
        newest = self.segment(60, 30, 10)
        await self.consolidator().consolidate_once()
        self.assertEqual((self.all_segments(), self.remembered), ([newest], []))
        self.switch_to_new_segment.assert_not_awaited()

    async def test_keeps_a_segment_without_entries_open_without_asking_the_rule(self) -> None:
        self.allows_closing.return_value = True
        empty = self.segment(60)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.all_segments(), [empty])
        self.allows_closing.assert_not_awaited()

    async def test_remembers_every_closed_segment_awaiting_a_digest_oldest_first(self) -> None:
        self.segments.record_digest_of(self.segment(180, 170), "EARLIER")
        first, second = self.segment(120, 110), self.segment(60, 50)
        self.segment(20, 1)
        await self.consolidator().consolidate_once()
        self.assertEqual(self.remembered, [first, second])

    async def test_files_a_closed_segment_only_once_nobody_else_holds_the_memory_lock(self) -> None:
        closed = self.segment(60, 50)
        self.segment(20, 1)
        async with self.memory_lock.held():
            consolidating = asyncio.create_task(self.consolidator().consolidate_once())
            await asyncio.sleep(0.3)
            self.assertEqual(self.remembered, [])
        await consolidating
        self.assertEqual(self.remembered, [closed])

    async def test_a_failure_stops_the_pass_and_the_rest_is_retried_on_the_next_check(self) -> None:
        first, second = self.segment(120, 110), self.segment(60, 50)
        self.segment(20, 1)
        self.remember.side_effect = ClaudeError("overloaded")
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            await self.consolidator().consolidate_once()
        self.assertIn("not digested yet and will be retried: overloaded", logs.output[0])
        self.assertEqual(self.remember.await_count, 1)
        self.remember.side_effect = self.mark_as_digested
        await self.consolidator().consolidate_once()
        self.assertEqual(self.remembered, [first, second])

    async def test_keeps_consolidating_on_its_interval(self) -> None:
        closed = self.segment(120, 110)
        self.segment(20, 1)
        task = asyncio.create_task(self.consolidator(seconds_between_checks=0.01).keep_consolidating())
        async with asyncio.timeout(10):
            while self.remembered != [closed]:
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
