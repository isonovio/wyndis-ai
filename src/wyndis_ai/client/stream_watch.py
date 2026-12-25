import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, NoReturn

from wyndis_ai.client.twitch import Stream, Twitch, TwitchError

_LOG = logging.getLogger(__name__)
_SECONDS_BETWEEN_CHECKS = 60

type StreamState = Stream | Literal["offline", "unknown"]


@dataclass
class StreamWatch:
    """What Twitch last said about a channel's stream, which is unknown before its first answer. `offline_since` is
    when this watch first saw the channel offline, so never before the service started."""

    login: str
    twitch: Twitch
    state: StreamState = field(default="unknown", init=False)
    offline_since: datetime | None = field(default=None, init=False)

    @property
    def is_live(self) -> bool:
        return isinstance(self.state, Stream)

    async def keep_watching(self) -> NoReturn:
        while True:
            await self.check()
            await asyncio.sleep(_SECONDS_BETWEEN_CHECKS)

    async def check(self) -> None:
        """A failure leaves the last answer in place."""
        try:
            state = await self.twitch.live_stream(self.login) or "offline"
        except TwitchError as error:
            _LOG.warning("%s: could not check whether the channel is live: %s", self.login, error)
            return
        is_news = self.state == "unknown" or self.is_live != isinstance(state, Stream)
        self.state = state
        if is_news:
            self.offline_since = None if self.is_live else datetime.now(UTC)
            _LOG.info("%s: %s", self.login, "live" if self.is_live else "offline")
