from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.journal import digest_writer
from wyndis_ai.assembly.state import speech_segments
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.speech.capture import SpeechCapture
from wyndis_ai.speech.memory import SpeechMemory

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


def speech_memory(config: Config, community: Community, channel: Channel, clients: Clients) -> SpeechMemory:
    return SpeechMemory(digest_writer(config, config.speech, community, channel, clients))
