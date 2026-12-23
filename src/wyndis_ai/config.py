from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated

import msgspec

from wyndis_ai.alerts.config import AlertsConfig
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.notes.config import NotesConfig
from wyndis_ai.server.http import ServerConfig
from wyndis_ai.sources.config import WebMirrorConfig
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.retention.config import RetentionConfig


@dataclass(frozen=True)
class Config:
    channels: Annotated[list[Channel], msgspec.Meta(min_length=1)]
    chat: JournalConfig
    speech: JournalConfig
    notes: NotesConfig
    answer: AnswerConfig
    data_dir: str = "."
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

    def channel(self, name: str) -> Channel:
        matches = [channel for channel in self.channels if channel.name == name]
        if not matches:
            raise ValueError(f"Unknown channel: {name}")
        return matches[0]


def load_config(file: Path) -> Config:
    config = msgspec.toml.decode(file.read_bytes(), type=Config)
    folder = file.resolve().parent
    return replace(
        config,
        data_dir=str(folder / config.data_dir),
        chat=config.chat.resolved_against(folder),
        speech=config.speech.resolved_against(folder),
        notes=config.notes.resolved_against(folder),
        answer=config.answer.resolved_against(folder),
        channels=[channel.resolved_against(folder) for channel in config.channels],
    )
