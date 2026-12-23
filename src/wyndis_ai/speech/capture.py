import asyncio
import logging
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn

from wyndis_ai.client import streamlink
from wyndis_ai.client.streamlink import AudioChunk, AudioStream
from wyndis_ai.client.transcription import Transcriber, TranscriptionError, Utterance
from wyndis_ai.journal.segments import Segments
from wyndis_ai.records.speech import SpeechEntry

_LOG = logging.getLogger(__name__)


def _entry_of(utterance: Utterance, chunk: AudioChunk) -> SpeechEntry:
    spoken_at = chunk.started_at + timedelta(seconds=utterance.start_seconds)
    return SpeechEntry(spoken_at.replace(microsecond=0), utterance.text)


@dataclass
class SpeechCapture:
    channel_url: str
    segments: Segments[SpeechEntry]
    transcriber: Transcriber
    seconds_per_chunk: float
    seconds_before_restart: float
    is_live: bool = field(default=False, init=False)

    async def keep_capturing(self) -> NoReturn:
        while True:
            async with streamlink.audio_stream(self.channel_url) as audio:
                await self._capture_until_the_stream_ends(audio)
            await asyncio.sleep(self.seconds_before_restart)

    async def switch_to_new_segment(self) -> None:
        self.segments.start_segment(datetime.now(UTC))

    async def _capture_until_the_stream_ends(self, audio: AudioStream) -> None:
        try:
            while chunk := await audio.read_chunk(self.seconds_per_chunk):
                self._set_live(True)
                self._append(await self._entries_of(chunk))
        finally:
            self._set_live(False)

    def _set_live(self, is_live: bool) -> None:
        if is_live != self.is_live:
            self.is_live = is_live
            _LOG.info("%s: speech capture %s", self.channel_url, "started" if is_live else "stopped")

    async def _entries_of(self, chunk: AudioChunk) -> list[SpeechEntry]:
        try:
            utterances = await self._transcribe(chunk)
        except TranscriptionError as error:
            _LOG.warning("%s: a chunk of speech is lost: %s", self.channel_url, error)
            return []
        return [_entry_of(utterance, chunk) for utterance in utterances]

    async def _transcribe(self, chunk: AudioChunk) -> list[Utterance]:
        with tempfile.NamedTemporaryFile(suffix=".ts") as audio_file:
            audio_file.write(chunk.mpeg_ts)
            audio_file.flush()
            return await self.transcriber.transcribe(Path(audio_file.name))

    def _append(self, entries: list[SpeechEntry]) -> None:
        if not entries:
            return
        segment = self.segments.newest_or_first_segment(datetime.now(UTC))
        with segment.file.open("ab") as file:
            file.write(b"".join(entry.to_line() for entry in entries))
