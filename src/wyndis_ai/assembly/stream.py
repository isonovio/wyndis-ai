from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx2

from wyndis_ai.client.stream_watch import StreamWatch
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.journal.closing import AfterStreamClosingRule
from wyndis_ai.journal.config import JournalConfig

_SECONDS_TO_WAIT_FOR_TWITCH = 10


@asynccontextmanager
async def twitch() -> AsyncGenerator[Twitch]:
    """Twitch from the environment, on an HTTP client that is open until the block ends."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_TWITCH) as http:
        yield Twitch.from_environment(http)


def closing_rule(
    journal: JournalConfig, stream_watch: StreamWatch, community_is_offline: Callable[[], bool]
) -> AfterStreamClosingRule:
    """A source's closing rule: the quiet period of its table, and the channel offline since its watch saw it so."""
    return AfterStreamClosingRule(
        quiet_period=timedelta(minutes=journal.quiet_minutes),
        channel_offline_since=lambda: stream_watch.offline_since,
        community_is_offline=community_is_offline,
    )
