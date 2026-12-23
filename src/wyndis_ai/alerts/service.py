import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NoReturn

from wyndis_ai.client.discord import DiscordError, DiscordWebhook

_LOG = logging.getLogger(__name__)
_SECONDS_BETWEEN_CHECKS = 60

type _PlaceInCode = tuple[str, int]


@dataclass(frozen=True)
class _Alert:
    text: str
    count: int

    def render(self) -> str:
        return self.text if self.count == 1 else f"{self.text} ({self.count} times)"


class AlertService(logging.Handler):
    """Posts what is logged from WARNING up. What one place in the code logs is posted at most once in the time
    between repeats, as its latest line and how often it came."""

    def __init__(self, webhook: DiscordWebhook, time_between_repeats: timedelta) -> None:
        super().__init__(logging.WARNING)
        self._webhook = webhook
        self._time_between_repeats = time_between_repeats
        self._waiting: dict[_PlaceInCode, _Alert] = {}
        self._posted_at: dict[_PlaceInCode, datetime] = {}

    def emit(self, record: logging.LogRecord) -> None:
        try:
            first_line = record.getMessage().partition("\n")[0]
        except Exception:
            self.handleError(record)
            return
        place = (record.pathname, record.lineno)
        count = self._waiting[place].count + 1 if place in self._waiting else 1
        self._waiting[place] = _Alert(f"{record.levelname} {record.name} {first_line}", count)

    async def keep_posting(self) -> NoReturn:
        while True:
            await self.post_due(datetime.now(UTC))
            await asyncio.sleep(_SECONDS_BETWEEN_CHECKS)

    async def post_due(self, now: datetime) -> None:
        for place in [place for place in self._waiting if self._is_due(place, now)]:
            alert = self._waiting.pop(place)
            try:
                await self._webhook.post(alert.render())
            except DiscordError as error:
                self._waiting.setdefault(place, alert)
                _LOG.warning("alerts not posted yet and will be retried: %s", error)
                return
            self._posted_at[place] = now

    def _is_due(self, place: _PlaceInCode, now: datetime) -> bool:
        return place not in self._posted_at or now - self._posted_at[place] >= self._time_between_repeats
