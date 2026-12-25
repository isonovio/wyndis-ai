from wyndis_ai.client.twitch import Twitch
from wyndis_ai.core.community import Community
from wyndis_ai.streams.community import CommunityStreams
from wyndis_ai.streams.watch import StreamWatch


def community_streams(community: Community, twitch: Twitch) -> CommunityStreams:
    return CommunityStreams([StreamWatch(channel, twitch) for channel in community.channels])
