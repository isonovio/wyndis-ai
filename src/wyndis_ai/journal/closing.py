from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from wyndis_ai.journal.segments import Timestamped


@dataclass(frozen=True)
class QuietOfflineClosingRule:
    quiet_period: timedelta
    channel_is_offline: Callable[[], bool]

    async def allows_closing(self, entries: Sequence[Timestamped], now: datetime, /) -> bool:
        return now - entries[-1].at >= self.quiet_period and self.channel_is_offline()
