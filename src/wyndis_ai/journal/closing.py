from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from wyndis_ai.core.community import Channel
from wyndis_ai.journal.segments import Timestamped
from wyndis_ai.streams.community import CommunityStreams


@dataclass(frozen=True)
class AfterStreamClosingRule:
    """Allows closing once after each stream: what began before the channel went offline, once it is quiet and no
    channel of the community is live, so that the prompt they share stays the same during a stream."""

    quiet_period: timedelta
    channel: Channel
    streams: CommunityStreams

    def allows_closing(self, entries: Sequence[Timestamped], now: datetime) -> bool:
        """Whether the newest segment may be closed now; `entries` are its own, and there is at least one."""
        offline_since = self.streams.offline_since(self.channel)
        if offline_since is None or not self.streams.all_offline():
            return False
        return entries[0].at < offline_since and now - entries[-1].at >= self.quiet_period
