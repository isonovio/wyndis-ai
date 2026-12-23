import asyncio
import tempfile
import unittest
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

from folders import folder_at
from wyndis_ai.client.streamlink import AudioChunk, AudioStream
from wyndis_ai.client.transcription import Transcriber, TranscriptionError, Utterance
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.capture import SpeechCapture

_URL = "https://www.twitch.tv/alice"
_START = datetime(2026, 12, 19, 19, 0, 0, 250_000, tzinfo=UTC)
_SECONDS_PER_CHUNK = 30


def _chunk(number: int) -> AudioChunk:
    return AudioChunk(_START + timedelta(seconds=number * _SECONDS_PER_CHUNK), f"audio {number}".encode())


async def _until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


class _Stream:
    def __init__(self) -> None:
        self.chunks: asyncio.Queue[AudioChunk | None] = asyncio.Queue()
        self.was_left = False

    async def read_chunk(self, seconds: float) -> AudioChunk | None:
        assert seconds == _SECONDS_PER_CHUNK
        return await self.chunks.get()


class SpeechCaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(folder_at(Path(temp.name) / "alice"), SpeechEntry.parse)
        self.streams = [_Stream(), _Stream(), _Stream()]
        self.opened: list[str] = []
        self.heard: list[tuple[str, bytes]] = []
        self.said: dict[bytes, list[Utterance] | TranscriptionError] = {}
        transcriber = cast(Transcriber, SimpleNamespace(transcribe=self.transcribe))
        self.capture = SpeechCapture(_URL, self.segments, transcriber, _SECONDS_PER_CHUNK, seconds_before_restart=0.01)
        patcher = patch("wyndis_ai.speech.capture.streamlink.audio_stream", self.audio_stream)
        patcher.start()
        self.addCleanup(patcher.stop)

    @asynccontextmanager
    async def audio_stream(self, channel_url: str) -> AsyncGenerator[AudioStream]:
        stream = self.streams[len(self.opened)]
        self.opened.append(channel_url)
        try:
            yield cast(AudioStream, stream)
        finally:
            stream.was_left = True

    async def transcribe(self, audio_file: Path) -> list[Utterance]:
        audio = audio_file.read_bytes()
        self.heard.append((audio_file.name, audio))
        said = self.said.get(audio, [])
        if isinstance(said, TranscriptionError):
            raise said
        return said

    async def start_capturing(self) -> asyncio.Task[None]:
        task: asyncio.Task[None] = asyncio.create_task(self.capture.keep_capturing())
        self.addAsyncCleanup(self.stop, task)
        return task

    async def stop(self, task: asyncio.Task[None]) -> None:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def capture_chunks(self, count: int, stream: int = 0) -> None:
        heard_before = len(self.heard)
        for number in range(count):
            self.streams[stream].chunks.put_nowait(_chunk(number))
        await _until(lambda: len(self.heard) == heard_before + count and self.streams[stream].chunks.empty())
        await asyncio.sleep(0)

    def all_segments(self) -> list[Segment[SpeechEntry]]:
        return self.segments.before(datetime.now(UTC))

    def entries(self) -> list[SpeechEntry]:
        return [entry for segment in self.all_segments() for entry in segment.entries(datetime.now(UTC))]

    async def test_appends_an_entry_per_utterance_at_the_second_it_was_said(self) -> None:
        self.said[b"audio 0"] = [Utterance(0, "We lost the pistol round."), Utterance(27.9, "Save the AK.")]
        self.said[b"audio 1"] = [Utterance(3.5, "Nice shot.")]
        await self.start_capturing()
        await self.capture_chunks(2)
        expected = [
            SpeechEntry(datetime(2026, 12, 19, 19, 0, 0, tzinfo=UTC), "We lost the pistol round."),
            SpeechEntry(datetime(2026, 12, 19, 19, 0, 28, tzinfo=UTC), "Save the AK."),
            SpeechEntry(datetime(2026, 12, 19, 19, 0, 33, tzinfo=UTC), "Nice shot."),
        ]
        self.assertEqual(self.entries(), expected)
        self.assertEqual(len(self.all_segments()), 1)
        self.assertEqual(self.opened, [_URL])

    async def test_hands_the_transcriber_each_chunk_as_an_mpeg_ts_file_that_is_gone_afterwards(self) -> None:
        await self.start_capturing()
        await self.capture_chunks(2)
        self.assertEqual([audio for _, audio in self.heard], [b"audio 0", b"audio 1"])
        for name, _ in self.heard:
            self.assertTrue(name.endswith(".ts"), name)
            self.assertFalse((Path(tempfile.gettempdir()) / name).exists())

    async def test_appends_to_the_newest_existing_segment(self) -> None:
        an_hour_ago = datetime.now(UTC) - timedelta(hours=1)
        older = self.segments.start_segment(an_hour_ago - timedelta(hours=1))
        newest = self.segments.start_segment(an_hour_ago)
        self.said[b"audio 0"] = [Utterance(0, "gg")]
        await self.start_capturing()
        await self.capture_chunks(1)
        self.assertEqual([entry.text for entry in newest.entries(datetime.now(UTC))], ["gg"])
        self.assertEqual(self.all_segments(), [older, newest])

    async def test_after_switching_to_a_new_segment_what_is_said_next_goes_there(self) -> None:
        earlier = self.segments.start_segment(datetime.now(UTC) - timedelta(hours=1))
        self.said[b"audio 0"] = [Utterance(0, "That was the last game, good night.")]
        self.said[b"audio 1"] = [Utterance(0, "Welcome in.")]
        await self.start_capturing()
        self.streams[0].chunks.put_nowait(_chunk(0))
        await _until(lambda: len(self.entries()) == 1)
        await self.capture.switch_to_new_segment()
        self.streams[0].chunks.put_nowait(_chunk(1))
        await _until(lambda: len(self.entries()) == 2)
        texts = [[entry.text for entry in segment.entries(datetime.now(UTC))] for segment in self.all_segments()]
        self.assertEqual(texts, [["That was the last game, good night."], ["Welcome in."]])
        self.assertEqual(self.all_segments()[0], earlier)

    async def test_audio_without_speech_adds_nothing_and_starts_no_segment(self) -> None:
        await self.start_capturing()
        await self.capture_chunks(2)
        self.assertEqual(self.all_segments(), [])

    async def test_a_failed_transcription_loses_that_chunk_with_a_warning_and_the_next_is_kept(self) -> None:
        self.said[b"audio 0"] = TranscriptionError("503: overloaded")
        self.said[b"audio 1"] = [Utterance(0, "Nice shot.")]
        await self.start_capturing()
        with self.assertLogs("wyndis_ai.speech.capture", "WARNING") as logs:
            await self.capture_chunks(2)
        self.assertIn(f"{_URL}: a chunk of speech is lost: 503: overloaded", logs.output[0])
        self.assertEqual([entry.text for entry in self.entries()], ["Nice shot."])

    async def test_the_channel_is_live_from_its_first_chunk_of_audio_until_the_stream_ends(self) -> None:
        await self.start_capturing()
        await _until(lambda: self.opened == [_URL])
        self.assertFalse(self.capture.is_live)
        with self.assertLogs("wyndis_ai.speech.capture", "INFO") as logs:
            await self.capture_chunks(2)
            self.assertTrue(self.capture.is_live)
            self.streams[0].chunks.put_nowait(None)
            await _until(lambda: self.streams[0].was_left)
        self.assertFalse(self.capture.is_live)
        lines = [f"INFO:wyndis_ai.speech.capture:{_URL}: speech capture {change}" for change in ("started", "stopped")]
        self.assertEqual(logs.output, lines)

    async def test_after_a_stream_ends_it_waits_for_the_next_one(self) -> None:
        self.said[b"audio 0"] = [Utterance(0, "gg")]
        await self.start_capturing()
        await self.capture_chunks(1)
        self.streams[0].chunks.put_nowait(None)
        await _until(lambda: self.opened == [_URL, _URL])
        await self.capture_chunks(1, stream=1)
        self.assertEqual([entry.text for entry in self.entries()], ["gg", "gg"])
        self.assertTrue(self.capture.is_live)

    async def test_cancelling_leaves_the_stream_and_the_channel_is_no_longer_live(self) -> None:
        task = await self.start_capturing()
        await self.capture_chunks(1)
        await self.stop(task)
        self.assertTrue(self.streams[0].was_left)
        self.assertFalse(self.capture.is_live)
