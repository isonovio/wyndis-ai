from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import msgspec

from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.consolidation import ConsolidationConfig

_Name = Annotated[str, msgspec.Meta(pattern=r"^[A-Za-z0-9_]+$")]
_TwitchUrl = Annotated[str, msgspec.Meta(pattern=r"^https://www\.twitch\.tv/[A-Za-z0-9_]+$")]
_Characters = Annotated[int, msgspec.Meta(gt=0)]
_Answers = Annotated[int, msgspec.Meta(ge=0)]
_Port = Annotated[int, msgspec.Meta(gt=0, lt=65536)]


@dataclass(frozen=True)
class Channel:
    name: _Name
    url: _TwitchUrl
    knowledge_files: Annotated[list[str], msgspec.Meta(min_length=1)]
    timezone: str = "UTC"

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
        return [Path(file).read_text("utf-8").strip() for file in self.knowledge_files]


@dataclass(frozen=True)
class Config:
    instructions_file: str
    channels: Annotated[list[Channel], msgspec.Meta(min_length=1)]
    consolidation: ConsolidationConfig
    data_dir: str = "."
    max_digest_characters: _Characters = 100_000
    max_answers_per_day: _Answers = 200
    port: _Port = 8080
    claude: ClaudeConfig = ClaudeConfig()

    def __post_init__(self) -> None:
        names = [channel.name.casefold() for channel in self.channels]
        if len(set(names)) != len(names):
            raise ValueError("Channel names must be unique")
        twitch_logins = [channel.twitch_login for channel in self.channels]
        if len(set(twitch_logins)) != len(twitch_logins):
            raise ValueError("Channel URLs must be unique")

    def channel(self, name: str) -> Channel:
        matches = [channel for channel in self.channels if channel.name == name]
        if not matches:
            raise ValueError(f"Unknown channel: {name}")
        return matches[0]

    def channel_with_twitch_login(self, twitch_login: str) -> Channel | None:
        matches = [channel for channel in self.channels if channel.twitch_login == twitch_login.casefold()]
        return matches[0] if matches else None

    def chat_folder(self, channel: Channel) -> Path:
        return Path(self.data_dir) / "chat" / channel.name

    @property
    def answers_folder(self) -> Path:
        return Path(self.data_dir) / "answers"


def _resolve_knowledge_files(channel: Channel, folder: Path) -> Channel:
    return replace(channel, knowledge_files=[str(folder / file) for file in channel.knowledge_files])


def load_config(path: Path) -> Config:
    config = msgspec.toml.decode(path.read_bytes(), type=Config)
    folder = path.resolve().parent
    return replace(
        config,
        instructions_file=str(folder / config.instructions_file),
        data_dir=str(folder / config.data_dir),
        consolidation=replace(
            config.consolidation, instructions_file=str(folder / config.consolidation.instructions_file)
        ),
        channels=[_resolve_knowledge_files(channel, folder) for channel in config.channels],
    )
