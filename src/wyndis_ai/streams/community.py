from dataclasses import dataclass
from datetime import datetime

from wyndis_ai.core.community import Channel
from wyndis_ai.streams.watch import StreamState, StreamWatch


@dataclass(frozen=True)
class CommunityStreams:
    """What Twitch last said about the streams of a community, from a watch on each of its channels."""

    watches: list[StreamWatch]

    def any_live(self) -> bool:
        return any(watch.is_live for watch in self.watches)

    def all_offline(self) -> bool:
        """False as long as one of the channels is unknown."""
        return all(watch.offline_since for watch in self.watches)

    def offline_since(self, channel: Channel) -> datetime | None:
        return next(watch.offline_since for watch in self.watches if watch.channel == channel)

    def states(self) -> dict[str, StreamState]:
        """The state of every channel by its name."""
        return {watch.channel.name: watch.state for watch in self.watches}
