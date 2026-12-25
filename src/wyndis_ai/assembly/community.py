from dataclasses import dataclass

from wyndis_ai.assembly.channel import ChannelService, channel_service
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.state import notes
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.config import Config
from wyndis_ai.core.community import Community


@dataclass(frozen=True)
class CommunityService:
    """Everything that runs for one community."""

    channels: list[ChannelService]

    def jobs(self) -> list[Job]:
        return [job for channel in self.channels for job in channel.jobs()]


def community_service(
    config: Config, community: Community, speech_transcriber: Transcriber, nightbot: Nightbot, twitch: Twitch
) -> CommunityService:
    """Its channels are handed the same notes, for the lock that keeps two of them from updating at once."""
    community_notes = notes(config, community)
    return CommunityService(
        channels=[
            channel_service(config, community, channel, community_notes, speech_transcriber, nightbot, twitch)
            for channel in community.channels
        ]
    )
