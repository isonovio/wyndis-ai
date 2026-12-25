from dataclasses import dataclass

from wyndis_ai.answer.service import AnswerService
from wyndis_ai.assembly.answer import answer_service
from wyndis_ai.assembly.channel import ChannelService, channel_service
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.state import notes
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.stream_watch import StreamWatch
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.config import Config
from wyndis_ai.core.community import Community


@dataclass(frozen=True)
class CommunityService:
    """Everything that runs for one community."""

    channels: list[ChannelService]
    cache_keeper: CacheKeeper
    answer_service: AnswerService

    def jobs(self) -> list[Job]:
        return [*(job for channel in self.channels for job in channel.jobs()), self.cache_keeper.keep_refreshing]


def community_service(
    config: Config, community: Community, speech_transcriber: Transcriber, nightbot: Nightbot, twitch: Twitch
) -> CommunityService:
    """Its channels are handed the same notes, for the lock that keeps two of them from updating at once. The last
    prompt is kept cached while one of them is live, so that a question after a long gap does not pay for all of it
    again."""
    community_notes = notes(config, community)
    stream_watches = [StreamWatch(channel.twitch_login, twitch) for channel in community.channels]

    def is_live() -> bool:
        return any(watch.is_live for watch in stream_watches)

    def is_offline() -> bool:
        return all(watch.offline_since for watch in stream_watches)

    claude = Claude.from_environment(config.answer.claude)
    cache_keeper = CacheKeeper(community.name, claude, is_wanted=is_live)
    return CommunityService(
        channels=[
            channel_service(config, community, channel, community_notes, stream_watch, is_offline, speech_transcriber)
            for channel, stream_watch in zip(community.channels, stream_watches, strict=True)
        ],
        cache_keeper=cache_keeper,
        answer_service=answer_service(config, community, stream_watches, claude, cache_keeper, nightbot),
    )
