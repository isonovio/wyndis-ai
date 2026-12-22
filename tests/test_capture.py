import asyncio
import tempfile
import unittest
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from folders import folder_at
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.records.chat import ChatEntry, parse_chat_line

type _Download = Callable[[str, Path], Awaitable[int]]


def _append_line(output_file: Path) -> None:
    with output_file.open("a") as output:
        output.write("line\n")


async def _append_until_cancelled(channel_url: str, output_file: Path) -> int:
    while True:
        _append_line(output_file)
        await asyncio.sleep(0.01)


async def _append_once_and_fail(channel_url: str, output_file: Path) -> int:
    _append_line(output_file)
    return 3


def _line_count(segment: Segment[ChatEntry]) -> int:
    return len(segment.file.read_bytes().splitlines())


async def _until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


class ChatCaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(folder_at(Path(temp.name) / "channel"), parse_chat_line)
        self.capture = ChatCapture("https://www.twitch.tv/alice", self.segments, 0.01)

    async def start_downloading(self, download: _Download) -> asyncio.Task[None]:
        patcher = patch("wyndis_ai.chat.capture.chat_downloader.download_chat", download)
        patcher.start()
        self.addCleanup(patcher.stop)
        task: asyncio.Task[None] = asyncio.create_task(self.capture.keep_downloading())
        self.addAsyncCleanup(self.stop, task)
        return task

    async def stop(self, task: asyncio.Task[None]) -> None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    def segments_so_far(self) -> list[Segment[ChatEntry]]:
        return self.segments.before(datetime.now(UTC))

    def only_segment_has_lines(self, at_least: int) -> bool:
        segments = self.segments_so_far()
        return len(segments) == 1 and _line_count(segments[0]) >= at_least

    async def test_starts_the_first_segment_and_appends_to_it(self) -> None:
        await self.start_downloading(_append_until_cancelled)
        await _until(lambda: self.only_segment_has_lines(1))

    async def test_appends_to_the_newest_existing_segment(self) -> None:
        an_hour_ago = datetime.now(UTC) - timedelta(hours=1)
        older = self.segments.start_segment(an_hour_ago - timedelta(hours=1))
        newest = self.segments.start_segment(an_hour_ago)
        await self.start_downloading(_append_until_cancelled)
        await _until(lambda: _line_count(newest) > 0)
        self.assertEqual(_line_count(older), 0)
        self.assertEqual(self.segments_so_far(), [older, newest])

    async def test_switching_moves_downloading_to_a_new_segment(self) -> None:
        previous = self.segments.start_segment(datetime.now(UTC) - timedelta(hours=1))
        await self.start_downloading(_append_until_cancelled)
        await _until(lambda: _line_count(previous) > 0)
        await self.capture.switch_to_new_segment()
        lines_when_switched = _line_count(previous)
        _, new = self.segments_so_far()
        await _until(lambda: _line_count(new) > 0)
        self.assertEqual(_line_count(previous), lines_when_switched)

    async def test_restarts_a_download_that_exits_into_the_same_segment(self) -> None:
        with self.assertLogs("wyndis_ai.chat.capture", "WARNING"):
            await self.start_downloading(_append_once_and_fail)
            await _until(lambda: self.only_segment_has_lines(3))

    async def test_cancelling_stops_the_download(self) -> None:
        task = await self.start_downloading(_append_until_cancelled)
        await _until(lambda: self.only_segment_has_lines(1))
        await self.stop(task)
        lines_when_stopped = _line_count(self.segments_so_far()[0])
        await asyncio.sleep(0.1)
        self.assertEqual(_line_count(self.segments_so_far()[0]), lines_when_stopped)
