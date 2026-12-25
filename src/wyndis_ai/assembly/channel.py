from dataclasses import dataclass

from wyndis_ai.assembly.chat import chat_capture, chat_consolidator
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.speech import speech_capture, speech_consolidator
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.capture import SpeechCapture
from wyndis_ai.streams.community import CommunityStreams


@dataclass(frozen=True)
class ChannelService:
    """Everything that runs for one channel: it records and digests its chat and speech."""

    chat_capture: ChatCapture
    speech_capture: SpeechCapture
    chat_consolidator: Consolidator[ChatEntry]
    speech_consolidator: Consolidator[SpeechEntry]

    def jobs(self) -> list[Job]:
        return [
            self.chat_capture.keep_downloading,
            self.speech_capture.keep_capturing,
            self.chat_consolidator.keep_consolidating,
            self.speech_consolidator.keep_consolidating,
        ]


def channel_service(
    config: Config,
    community: Community,
    channel: Channel,
    notes: Notes,
    streams: CommunityStreams,
    speech_transcriber: Transcriber,
) -> ChannelService:
    chat = chat_capture(config, community, channel)
    speech = speech_capture(config, community, channel, speech_transcriber)
    return ChannelService(
        chat_capture=chat,
        speech_capture=speech,
        chat_consolidator=chat_consolidator(config, community, channel, chat, notes, streams),
        speech_consolidator=speech_consolidator(config, community, channel, speech, streams),
    )
