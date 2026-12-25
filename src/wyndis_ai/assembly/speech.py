from datetime import timedelta

from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.sources import system_blocks_reader
from wyndis_ai.assembly.state import speech_segments
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.closing import AfterStreamClosingRule
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.capture import SpeechCapture
from wyndis_ai.speech.memory import SpeechMemory
from wyndis_ai.streams.community import CommunityStreams

_SECONDS_OF_AUDIO_PER_CHUNK = 30
_SECONDS_BEFORE_REOPENING_AN_AUDIO_STREAM = 15


def speech_capture(config: Config, community: Community, channel: Channel, transcriber: Transcriber) -> SpeechCapture:
    return SpeechCapture(
        channel_url=channel.url,
        segments=speech_segments(config, community, channel),
        transcriber=transcriber,
        seconds_per_chunk=_SECONDS_OF_AUDIO_PER_CHUNK,
        seconds_before_restart=_SECONDS_BEFORE_REOPENING_AN_AUDIO_STREAM,
    )


def speech_consolidator(
    config: Config,
    community: Community,
    channel: Channel,
    capture: SpeechCapture,
    streams: CommunityStreams,
    clients: Clients,
) -> Consolidator[SpeechEntry]:
    return Consolidator(
        segments=capture.segments,
        closing_rule=AfterStreamClosingRule(timedelta(minutes=config.speech.quiet_minutes), channel, streams),
        capture=capture,
        memory=_speech_memory(config, community, channel, clients),
        seconds_between_checks=config.speech.minutes_between_checks * 60,
    )


def _speech_memory(config: Config, community: Community, channel: Channel, clients: Clients) -> SpeechMemory:
    read_digest_prompt = system_blocks_reader(config, community, channel, config.speech.digest_instructions_file)
    digest_composer = DigestComposer(read_digest_prompt, community.zone_info)
    return SpeechMemory(clients.claude(config.speech.claude), digest_composer)
