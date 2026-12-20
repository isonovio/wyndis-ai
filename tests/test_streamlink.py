import asyncio
import sys
import unittest
from asyncio import StreamReader
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from wyndis_ai.client.streamlink import AudioStream, audio_stream

_URL = "https://www.twitch.tv/alice"
_PACKET = bytes(range(188))
_A_MOMENT = 0.05


class AudioStreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.output = StreamReader()
        self.audio = AudioStream(self.output)

    async def read_chunk(self) -> bytes | None:
        chunk = await self.audio.read_chunk(_A_MOMENT)
        return chunk.mpeg_ts if chunk else None

    async def test_a_chunk_is_the_audio_that_arrives_within_the_time_and_starts_when_the_first_arrives(self) -> None:
        self.output.feed_data(_PACKET)
        asyncio.get_running_loop().call_later(_A_MOMENT / 5, self.output.feed_data, _PACKET * 2)
        chunk = await self.audio.read_chunk(_A_MOMENT)
        assert chunk
        self.assertEqual(chunk.mpeg_ts, _PACKET * 3)
        self.assertLess(datetime.now(UTC) - chunk.started_at, timedelta(seconds=5))

    async def test_waits_for_audio_however_long_it_takes_before_the_time_starts(self) -> None:
        asyncio.get_running_loop().call_later(_A_MOMENT * 3, self.output.feed_data, _PACKET)
        self.assertEqual(await self.read_chunk(), _PACKET)

    async def test_audio_that_arrives_after_the_time_is_the_next_chunk(self) -> None:
        self.output.feed_data(_PACKET)
        self.assertEqual(await self.read_chunk(), _PACKET)
        self.output.feed_data(_PACKET * 2)
        self.assertEqual(await self.read_chunk(), _PACKET * 2)

    async def test_a_chunk_holds_whole_packets_and_the_rest_opens_the_next_chunk(self) -> None:
        self.output.feed_data(_PACKET + _PACKET[:100])
        self.assertEqual(await self.read_chunk(), _PACKET)
        self.output.feed_data(_PACKET[100:] + _PACKET)
        self.assertEqual(await self.read_chunk(), _PACKET * 2)

    async def test_the_end_of_the_stream_ends_a_chunk_early_and_there_is_none_after_it(self) -> None:
        self.output.feed_data(_PACKET)
        self.output.feed_eof()
        chunk = await self.audio.read_chunk(seconds=3600)
        assert chunk
        self.assertEqual(chunk.mpeg_ts, _PACKET)
        self.assertIsNone(await self.audio.read_chunk(seconds=3600))

    async def test_reads_the_audio_only_stream_from_streamlink_which_waits_for_the_channel_to_stream(self) -> None:
        commands: list[tuple[str, ...]] = []

        @asynccontextmanager
        async def child_process_output(*command: str) -> AsyncGenerator[StreamReader]:
            commands.append(command)
            yield self.output

        self.output.feed_data(_PACKET)
        with patch("wyndis_ai.client.streamlink.child_process_output", child_process_output):
            async with audio_stream(_URL) as audio:
                chunk = await audio.read_chunk(_A_MOMENT)
        assert chunk
        self.assertEqual(chunk.mpeg_ts, _PACKET)
        streamlink = (sys.executable, "-m", "streamlink", "--no-config")
        self.assertEqual(commands, [(*streamlink, "--stdout", "--retry-streams", "60", _URL, "audio_only")])
