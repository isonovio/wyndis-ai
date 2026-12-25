from dataclasses import dataclass, field
from functools import cached_property
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import msgspec

_Name = Annotated[str, msgspec.Meta(pattern=r"^[A-Za-z0-9_]+$")]
_TwitchUrl = Annotated[str, msgspec.Meta(pattern=r"^https://www\.twitch\.tv/[A-Za-z0-9_]+$")]
_Source = Annotated[str, msgspec.Meta(pattern=r"^(https://[^\s\"<>]+|(?!.*://).+)$")]


def is_web_address(source: str) -> bool:
    return source.startswith("https://")


@dataclass(frozen=True)
class Channel:
    name: _Name
    url: _TwitchUrl

    @property
    def twitch_login(self) -> str:
        return self.url.rsplit("/", 1)[-1].casefold()

    @property
    def address(self) -> str:
        """How a prompt names it."""
        return f"twitch.tv/{self.twitch_login}"


@dataclass(frozen=True)
class Community:
    """Channels with largely the same viewers, and what they have in common."""

    name: _Name
    channels: Annotated[list[Channel], msgspec.Meta(min_length=1)]
    knowledge_files: Annotated[list[_Source], msgspec.Meta(min_length=1)]
    timezone: str = "UTC"
    reference_files: list[_Source] = field(default_factory=list[str])

    def __post_init__(self) -> None:
        try:
            _ = self.zone_info
        except ZoneInfoNotFoundError:
            raise ValueError(f"Unknown timezone: {self.timezone}") from None

    @cached_property
    def zone_info(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def sources(self) -> list[str]:
        return [*self.knowledge_files, *self.reference_files]
