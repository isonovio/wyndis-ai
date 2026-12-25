from dataclasses import dataclass

from wyndis_ai.answer.service import AnswerService
from wyndis_ai.assembly.answer import answer_service
from wyndis_ai.assembly.channel import ChannelService, channel_service
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.state import notes
from wyndis_ai.assembly.streams import community_streams
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.config import Config
from wyndis_ai.core.community import Community
from wyndis_ai.streams.community import CommunityStreams


@dataclass(frozen=True)
class CommunityService:
    """Everything that runs for one community."""

    streams: CommunityStreams
    channels: list[ChannelService]
    cache_keeper: CacheKeeper
    answer_service: AnswerService

    def jobs(self) -> list[Job]:
        return [
            *(watch.keep_watching for watch in self.streams.watches),
            *(job for channel in self.channels for job in channel.jobs()),
            self.cache_keeper.keep_refreshing,
        ]


def community_service(
    config: Config, community: Community, speech_transcriber: Transcriber, nightbot: Nightbot, twitch: Twitch
) -> CommunityService:
    """Its channels are handed the same notes, for the lock that keeps two of them from updating at once. The last
    prompt is kept cached while one of them is live, so that a question after a long gap does not pay for all of it
    again."""
    community_notes = notes(config, community)
    streams = community_streams(community, twitch)
    claude = Claude.from_environment(config.answer.claude)
    cache_keeper = CacheKeeper(community.name, claude, is_wanted=streams.any_live)
    return CommunityService(
        streams=streams,
        channels=[
            channel_service(config, community, channel, community_notes, streams, speech_transcriber)
            for channel in community.channels
        ],
        cache_keeper=cache_keeper,
        answer_service=answer_service(config, community, streams, claude, cache_keeper, nightbot),
    )
