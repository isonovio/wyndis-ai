import asyncio
import logging
from dataclasses import dataclass, field
from typing import NoReturn

from wyndis_ai.client.twitch import Stream, Twitch, TwitchError

_LOG = logging.getLogger(__name__)
_SECONDS_BETWEEN_CHECKS = 60


@dataclass
class StreamWatch:
    """What Twitch last said about a channel's stream; before its first answer the channel is neither live nor
    offline."""

    login: str
    twitch: Twitch
    stream: Stream | None = field(default=None, init=False)
    _was_answered: bool = field(default=False, init=False, repr=False)

    @property
    def is_live(self) -> bool:
        return self.stream is not None

    @property
    def is_offline(self) -> bool:
        return self._was_answered and self.stream is None

    async def keep_watching(self) -> NoReturn:
        while True:
            await self.check()
            await asyncio.sleep(_SECONDS_BETWEEN_CHECKS)

    async def check(self) -> None:
        """A failure leaves the last answer in place."""
        try:
            stream = await self.twitch.live_stream(self.login)
        except TwitchError as error:
            _LOG.warning("%s: could not check whether the channel is live: %s", self.login, error)
            return
        is_news = not self._was_answered or self.is_live != (stream is not None)
        self.stream, self._was_answered = stream, True
        if is_news:
            _LOG.info("%s: %s", self.login, "live" if self.is_live else "offline")
