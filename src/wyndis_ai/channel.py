from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import msgspec

_Name = Annotated[str, msgspec.Meta(pattern=r"^[A-Za-z0-9_]+$")]
_TwitchUrl = Annotated[str, msgspec.Meta(pattern=r"^https://www\.twitch\.tv/[A-Za-z0-9_]+$")]


def _read_each(files: list[str]) -> list[str]:
    return [Path(file).read_text("utf-8").strip() for file in files]


@dataclass(frozen=True)
class Channel:
    name: _Name
    url: _TwitchUrl
    knowledge_files: Annotated[list[str], msgspec.Meta(min_length=1)]
    timezone: str = "UTC"
    answer_knowledge_files: list[str] = field(default_factory=list[str])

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

    def read_knowledge(self) -> list[str]:
        return _read_each(self.knowledge_files)

    def read_answer_knowledge(self) -> list[str]:
        return _read_each(self.answer_knowledge_files)
