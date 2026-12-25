from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import msgspec

from wyndis_ai.alerts.config import AlertsConfig
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.core.community import Channel, Community, is_web_address
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.notes.config import NotesConfig
from wyndis_ai.server.http import ServerConfig
from wyndis_ai.sources.config import WebMirrorConfig
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.folder import State
from wyndis_ai.state.retention.config import RetentionConfig


def _require_unique(what: str, texts: Iterable[str]) -> None:
    """Two texts that differ only by case count as the same."""
    folded = [text.casefold() for text in texts]
    if len(set(folded)) != len(folded):
        raise ValueError(f"{what} must be unique")


@dataclass(frozen=True)
class Config:
    """The settings in a configuration file, and the state it is kept in. A file named by a setting is a path in that
    state."""

    communities: Annotated[list[Community], msgspec.Meta(min_length=1)]
    chat: JournalConfig
    speech: JournalConfig
    notes: NotesConfig
    answer: AnswerConfig
    state: State
    server: ServerConfig = ServerConfig()
    web_mirror: WebMirrorConfig = WebMirrorConfig()
    backup: BackupConfig | None = None
    retention: RetentionConfig | None = None
    alerts: AlertsConfig | None = None

    def __post_init__(self) -> None:
        channels = [channel for _, channel in self.channels()]
        _require_unique("Community names", (community.name for community in self.communities))
        _require_unique("Channel names", (channel.name for channel in channels))
        _require_unique("Channel URLs", (channel.url for channel in channels))

    def channels(self) -> list[tuple[Community, Channel]]:
        """Every channel, after the community it belongs to."""
        return [(community, channel) for community in self.communities for channel in community.channels]

    def channel(self, name: str) -> tuple[Community, Channel]:
        for community, channel in self.channels():
            if channel.name == name:
                return community, channel
        raise ValueError(f"Unknown channel: {name}")

    def named_files(self) -> list[str]:
        instructions = [
            self.chat.digest_instructions_file,
            self.speech.digest_instructions_file,
            self.notes.instructions_file,
            self.answer.instructions_file,
        ]
        sources = [
            source for community in self.communities for source in community.sources if not is_web_address(source)
        ]
        return list(dict.fromkeys([*instructions, *sources]))


def state_of(config_file: Path) -> State:
    """The state a configuration file is kept in: the folder it is in."""
    return State(config_file.resolve().parent)


def load_config(config_file: Path) -> Config:
    """Raises a `ValueError` when a setting is not valid and a `FileNotFoundError` when it names a missing file."""
    tables = msgspec.toml.decode(config_file.read_bytes())
    config = msgspec.convert({**tables, "state": state_of(config_file)}, type=Config, from_attributes=True)
    missing = [path for path in config.named_files() if not config.state.file_of(path).is_file()]
    if missing:
        raise FileNotFoundError(f"{config_file} names files that are not in its folder: {', '.join(missing)}")
    return config
