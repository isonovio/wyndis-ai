from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import msgspec

from wyndis_ai.alerts.config import AlertsConfig
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.core.channel import Channel, is_web_address
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.notes.config import NotesConfig
from wyndis_ai.server.http import ServerConfig
from wyndis_ai.sources.config import WebMirrorConfig
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.folder import State
from wyndis_ai.state.retention.config import RetentionConfig


@dataclass(frozen=True)
class Config:
    """The settings in a configuration file, and the state it is kept in. A file named by a setting is a path in that
    state."""

    channels: Annotated[list[Channel], msgspec.Meta(min_length=1)]
    chat: JournalConfig
    speech: JournalConfig
    notes: NotesConfig
    answer: AnswerConfig
    state: State
    server: ServerConfig = ServerConfig()
    claude: ClaudeConfig = ClaudeConfig()
    web_mirror: WebMirrorConfig = WebMirrorConfig()
    backup: BackupConfig | None = None
    retention: RetentionConfig | None = None
    alerts: AlertsConfig | None = None

    def __post_init__(self) -> None:
        names = [channel.name.casefold() for channel in self.channels]
        if len(set(names)) != len(names):
            raise ValueError("Channel names must be unique")
        twitch_logins = [channel.twitch_login for channel in self.channels]
        if len(set(twitch_logins)) != len(twitch_logins):
            raise ValueError("Channel URLs must be unique")
        timezones: dict[str, str] = {}
        for channel in self.channels:
            if timezones.setdefault(channel.notes_name, channel.timezone) != channel.timezone:
                raise ValueError(f"Channels that share notes must have the same timezone: {channel.notes_name}")

    def channel(self, name: str) -> Channel:
        matches = [channel for channel in self.channels if channel.name == name]
        if not matches:
            raise ValueError(f"Unknown channel: {name}")
        return matches[0]

    def named_files(self) -> list[str]:
        instructions = [
            self.chat.digest_instructions_file,
            self.speech.digest_instructions_file,
            self.notes.instructions_file,
            self.answer.instructions_file,
        ]
        sources = [source for channel in self.channels for source in channel.sources if not is_web_address(source)]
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
