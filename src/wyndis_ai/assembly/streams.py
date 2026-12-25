from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2

from wyndis_ai.client.twitch import Twitch
from wyndis_ai.core.community import Community
from wyndis_ai.streams.community import CommunityStreams
from wyndis_ai.streams.watch import StreamWatch

_SECONDS_TO_WAIT_FOR_TWITCH = 10


@asynccontextmanager
async def twitch() -> AsyncGenerator[Twitch]:
    """Twitch from the environment, on an HTTP client that is open until the block ends."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_TWITCH) as http:
        yield Twitch.from_environment(http)


def community_streams(community: Community, twitch: Twitch) -> CommunityStreams:
    return CommunityStreams([StreamWatch(channel, twitch) for channel in community.channels])
