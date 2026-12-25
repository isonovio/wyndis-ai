import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import NoReturn, Self

from wyndis_ai.client.discord import DiscordError, DiscordWebhook

_LOG = logging.getLogger(__name__)
_SECONDS_BETWEEN_CHECKS = 60

type _PlaceInCode = tuple[str, int]
type _Kind = _PlaceInCode | str


@dataclass(frozen=True)
class _Alert:
    text: str
    logged_at: datetime
    count: int = 1

    def render(self) -> str:
        time = f"{self.logged_at:%H:%M} UTC"
        return f"{self.text} ({time})" if self.count == 1 else f"{self.text} ({self.count} times, last at {time})"

    def count_earlier(self, earlier: Self | None) -> Self:
        return self if earlier is None else replace(self, count=self.count + earlier.count)


class AlertService(logging.Handler):
    """Posts what is logged from WARNING up. What one place in the code logs is posted at most once in the time
    between repeats, as its latest line with its time and how often it came."""

    def __init__(self, webhook: DiscordWebhook, time_between_repeats: timedelta) -> None:
        super().__init__(logging.WARNING)
        self._webhook = webhook
        self._time_between_repeats = time_between_repeats
        self._waiting: dict[_Kind, _Alert] = {}
        self._posted_at: dict[_Kind, datetime] = {}

    def emit(self, record: logging.LogRecord) -> None:
        try:
            first_line = record.getMessage().partition("\n")[0]
        except Exception:
            self.handleError(record)
            return
        logged_at = datetime.fromtimestamp(record.created, UTC)
        self._add((record.pathname, record.lineno), _Alert(f"{record.levelname} {record.name} {first_line}", logged_at))

    @asynccontextmanager
    async def listening(self) -> AsyncGenerator[None]:
        """Takes what any logger logs until the block ends, then posts what is due and the error that ended it, if
        one did."""
        logging.root.addHandler(self)
        try:
            yield
        except Exception as error:
            self._add("stopped", _Alert(f"stopped by {error!r}", datetime.now(UTC)))
            raise
        finally:
            logging.root.removeHandler(self)
            await self.post_due(datetime.now(UTC))

    async def keep_posting(self) -> NoReturn:
        """Posts first that the service started."""
        self._add("started", _Alert("started", datetime.now(UTC)))
        while True:
            await self.post_due(datetime.now(UTC))
            await asyncio.sleep(_SECONDS_BETWEEN_CHECKS)

    async def post_due(self, now: datetime) -> None:
        for kind in [kind for kind in self._waiting if self._is_due(kind, now)]:
            alert = self._waiting.pop(kind)
            try:
                await self._webhook.post(alert.render())
            except DiscordError as error:
                newer = self._waiting.get(kind)
                self._waiting[kind] = alert if newer is None else newer.count_earlier(alert)
                _LOG.warning("alerts not posted yet and will be retried: %s", error)
                return
            self._posted_at[kind] = now

    def _add(self, kind: _Kind, alert: _Alert) -> None:
        self._waiting[kind] = alert.count_earlier(self._waiting.get(kind))

    def _is_due(self, kind: _Kind, now: datetime) -> bool:
        return kind not in self._posted_at or now - self._posted_at[kind] >= self._time_between_repeats
