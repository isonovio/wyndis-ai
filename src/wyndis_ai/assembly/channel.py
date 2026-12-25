from dataclasses import dataclass

from wyndis_ai.answer.service import AnswerService
from wyndis_ai.assembly.answer import answer_service
from wyndis_ai.assembly.chat import chat_capture, chat_consolidator
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.speech import speech_capture, speech_consolidator
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.stream_watch import StreamWatch
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.capture import SpeechCapture


@dataclass(frozen=True)
class ChannelService:
    """Everything that runs for one channel."""

    stream_watch: StreamWatch
    chat_capture: ChatCapture
    speech_capture: SpeechCapture
    chat_consolidator: Consolidator[ChatEntry]
    speech_consolidator: Consolidator[SpeechEntry]
    cache_keeper: CacheKeeper
    answer_service: AnswerService

    def jobs(self) -> list[Job]:
        return [
            self.stream_watch.keep_watching,
            self.chat_capture.keep_downloading,
            self.speech_capture.keep_capturing,
            self.chat_consolidator.keep_consolidating,
            self.speech_consolidator.keep_consolidating,
            self.cache_keeper.keep_refreshing,
        ]


def channel_service(
    config: Config,
    community: Community,
    channel: Channel,
    notes: Notes,
    speech_transcriber: Transcriber,
    nightbot: Nightbot,
    twitch: Twitch,
) -> ChannelService:
    """The last prompt is kept cached while the channel is live, so that a question after a long gap does not pay for
    all of it again."""
    stream_watch = StreamWatch(channel.twitch_login, twitch)
    chat = chat_capture(config, community, channel)
    speech = speech_capture(config, community, channel, speech_transcriber)
    claude = Claude.from_environment(config.answer.claude)
    cache_keeper = CacheKeeper(channel.name, claude, is_wanted=lambda: stream_watch.is_live)
    return ChannelService(
        stream_watch=stream_watch,
        chat_capture=chat,
        speech_capture=speech,
        chat_consolidator=chat_consolidator(config, community, channel, chat, notes, stream_watch),
        speech_consolidator=speech_consolidator(config, community, channel, speech, stream_watch),
        cache_keeper=cache_keeper,
        answer_service=answer_service(config, community, channel, stream_watch, claude, cache_keeper, nightbot),
    )
