from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from wyndis_ai.journal.segments import Timestamped


@dataclass(frozen=True)
class AfterStreamClosingRule:
    """Allows closing once after each stream: what began before the channel went offline, once it is quiet and no
    channel of the community is live, so that the prompt they share stays the same during a stream."""

    quiet_period: timedelta
    channel_offline_since: Callable[[], datetime | None]
    community_is_offline: Callable[[], bool]

    async def allows_closing(self, entries: Sequence[Timestamped], now: datetime, /) -> bool:
        offline_since = self.channel_offline_since()
        if offline_since is None or not self.community_is_offline():
            return False
        return entries[0].at < offline_since and now - entries[-1].at >= self.quiet_period
