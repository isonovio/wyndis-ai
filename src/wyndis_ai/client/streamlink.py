import asyncio
import sys
from asyncio import StreamReader
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime

import msgspec

from wyndis_ai.client.process import child_process_output, read_child_process_output

_STREAMLINK = [sys.executable, "-m", "streamlink", "--no-config"]
_COMMAND = [*_STREAMLINK, "--json"]
_AUDIO_COMMAND = [*_STREAMLINK, "--stdout", "--retry-streams", "60"]
_AUDIO_QUALITY = "audio_only"
_NOT_STREAMING = "No playable streams found"
_PACKET_SIZE = 188
_MOST_BYTES_PER_READ = 64 * 1024


class StreamlinkError(Exception):
    pass


class _Result(msgspec.Struct):
    error: str | None = None


async def is_streaming(channel_url: str) -> bool:
    output = await read_child_process_output(*_COMMAND, channel_url)
    try:
        result = msgspec.json.decode(output, type=_Result)
    except msgspec.DecodeError as error:
        raise StreamlinkError(f"unreadable output: {error}") from error
    if result.error is None:
        return True
    if result.error.startswith(_NOT_STREAMING):
        return False
    raise StreamlinkError(result.error)


@dataclass(frozen=True)
class AudioChunk:
    started_at: datetime
    mpeg_ts: bytes


@dataclass
class AudioStream:
    output: StreamReader
    _incomplete_packet: bytes = field(default=b"", init=False, repr=False)

    async def read_chunk(self, seconds: float) -> AudioChunk | None:
        """Waits for audio, then takes the whole packets arriving within `seconds`; `None` once the stream has ended."""
        first = await self.output.read(_MOST_BYTES_PER_READ)
        if not first:
            return None
        started_at = datetime.now(UTC)
        received = [self._incomplete_packet, first]
        with suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                while more := await self.output.read(_MOST_BYTES_PER_READ):
                    received.append(more)
        audio = b"".join(received)
        size_of_whole_packets = len(audio) - len(audio) % _PACKET_SIZE
        self._incomplete_packet = audio[size_of_whole_packets:]
        return AudioChunk(started_at, audio[:size_of_whole_packets])


@asynccontextmanager
async def audio_stream(channel_url: str) -> AsyncGenerator[AudioStream]:
    """The channel's audio from when it next streams until that stream ends; leaving stops Streamlink."""
    async with child_process_output(*_AUDIO_COMMAND, channel_url, _AUDIO_QUALITY) as output:
        yield AudioStream(output)
