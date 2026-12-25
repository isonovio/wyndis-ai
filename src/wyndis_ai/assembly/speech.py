from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

import httpx2

from wyndis_ai.assembly.sources import system_blocks_reader
from wyndis_ai.assembly.state import speech_segments
from wyndis_ai.assembly.stream import closing_rule
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.cloudflare_whisper import CloudflareWhisper
from wyndis_ai.client.stream_watch import StreamWatch
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.capture import SpeechCapture
from wyndis_ai.speech.memory import SpeechMemory

_SECONDS_OF_AUDIO_PER_CHUNK = 30
_SECONDS_BEFORE_REOPENING_AN_AUDIO_STREAM = 15
_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT = 60


@asynccontextmanager
async def transcriber() -> AsyncGenerator[Transcriber]:
    """The transcriber from the environment, the one place where the provider is chosen, on an HTTP client that
    is open until the block ends."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT) as http:
        yield CloudflareWhisper.from_environment(http)


def speech_capture(
    config: Config, community: Community, channel: Channel, speech_transcriber: Transcriber
) -> SpeechCapture:
    return SpeechCapture(
        channel_url=channel.url,
        segments=speech_segments(config, community, channel),
        transcriber=speech_transcriber,
        seconds_per_chunk=_SECONDS_OF_AUDIO_PER_CHUNK,
        seconds_before_restart=_SECONDS_BEFORE_REOPENING_AN_AUDIO_STREAM,
    )


def speech_consolidator(
    config: Config,
    community: Community,
    channel: Channel,
    capture: SpeechCapture,
    stream_watch: StreamWatch,
    community_is_offline: Callable[[], bool],
) -> Consolidator[SpeechEntry]:
    return Consolidator(
        segments=capture.segments,
        closing_rule=closing_rule(config.speech, stream_watch, community_is_offline),
        capture=capture,
        memory=_speech_memory(config, community, channel),
        seconds_between_checks=config.speech.minutes_between_checks * 60,
    )


def _speech_memory(config: Config, community: Community, channel: Channel) -> SpeechMemory:
    read_digest_prompt = system_blocks_reader(config, community, channel, config.speech.digest_instructions_file)
    claude = Claude.from_environment(config.speech.claude)
    return SpeechMemory(claude, DigestComposer(read_digest_prompt, community.zone_info))
