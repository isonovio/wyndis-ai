from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Annotated, Self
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
    def twitch_login(self) -> str:
        return self.url.rsplit("/", 1)[-1].casefold()

    @property
    def sources(self) -> list[str]:
        return [*self.knowledge_files, *self.reference_files]

    def resolved_against(self, folder: Path) -> Self:
        return replace(
            self,
            knowledge_files=_resolved_sources(self.knowledge_files, folder),
            reference_files=_resolved_sources(self.reference_files, folder),
        )


def _resolved_sources(sources: list[str], folder: Path) -> list[str]:
    return [source if is_web_address(source) else str(folder / source) for source in sources]
