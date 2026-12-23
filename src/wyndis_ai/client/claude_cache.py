import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import NoReturn

from wyndis_ai.client.claude import CACHE_LIFETIME, Claude, ClaudeError

_LOG = logging.getLogger(__name__)
_SECONDS_BETWEEN_CHECKS = 60
_REFRESHED_BEFORE_THE_END = timedelta(minutes=10)


@dataclass(frozen=True)
class _KeptBlocks:
    system_blocks: list[str]
    cached_user_blocks: list[str]
    read_at: datetime


@dataclass
class CacheKeeper:
    """Keeps the last blocks it was given in Claude's cache for as long as they are wanted."""

    name: str
    claude: Claude
    is_wanted: Callable[[], bool]
    _kept: _KeptBlocks | None = field(default=None, init=False, repr=False)

    def keep(self, system_blocks: list[str], cached_user_blocks: list[str], read_at: datetime) -> None:
        self._kept = _KeptBlocks(system_blocks, cached_user_blocks, read_at) if cached_user_blocks else None

    async def keep_refreshing(self) -> NoReturn:
        while True:
            await asyncio.sleep(_SECONDS_BETWEEN_CHECKS)
            await self.refresh_if_expiring(datetime.now(UTC))

    async def refresh_if_expiring(self, now: datetime) -> None:
        if self._kept is None:
            return
        time_left = self._kept.read_at + CACHE_LIFETIME - now
        if time_left <= timedelta(0):
            self._kept = None
        elif time_left <= _REFRESHED_BEFORE_THE_END and self.is_wanted():
            await self._refresh(self._kept, now)

    async def _refresh(self, kept: _KeptBlocks, now: datetime) -> None:
        """A failure is tried again at the next check."""
        try:
            await self.claude.refresh_cache(kept.system_blocks, kept.cached_user_blocks)
        except ClaudeError as error:
            _LOG.warning("%s: not kept in Claude's cache: %s", self.name, error)
            return
        if self._kept is kept:
            self._kept = replace(kept, read_at=now)
