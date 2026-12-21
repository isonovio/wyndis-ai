from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated

import msgspec

from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.notes.config import NotesConfig
from wyndis_ai.server.http import ServerConfig
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.web_mirror.config import WebMirrorConfig
from wyndis_ai.state.web_mirror.sources import is_web_address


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

    def chat_folder(self, channel: Channel) -> Path:
        return Path(self.data_dir) / "chat" / channel.name

    def speech_folder(self, channel: Channel) -> Path:
        return Path(self.data_dir) / "speech" / channel.name

    def notes_folder(self, channel: Channel) -> Path:
        return Path(self.data_dir) / "notes" / channel.name

    @property
    def answers_folder(self) -> Path:
        return Path(self.data_dir) / "answers"

    @property
    def backup_manifest_file(self) -> Path:
        return Path(self.data_dir) / ".backup-manifest.json"

    @property
    def memory_lock_file(self) -> Path:
        return Path(self.data_dir) / ".memory.lock"

    @property
    def web_mirror_folder(self) -> Path:
        return Path(self.data_dir) / "web-mirror"

    @property
    def web_pages(self) -> list[str]:
        """Every web page that a channel lists as a source, each address once."""
        addresses = (source for channel in self.channels for source in channel.sources if is_web_address(source))
        return list(dict.fromkeys(addresses))


def _resolve_digest_instructions(journal: JournalConfig, folder: Path) -> JournalConfig:
    return replace(journal, digest_instructions_file=str(folder / journal.digest_instructions_file))


def _resolve(sources: list[str], folder: Path) -> list[str]:
    return [source if is_web_address(source) else str(folder / source) for source in sources]


def _resolve_sources(channel: Channel, folder: Path) -> Channel:
    return replace(
        channel,
        knowledge_files=_resolve(channel.knowledge_files, folder),
        reference_files=_resolve(channel.reference_files, folder),
    )


def load_config(path: Path) -> Config:
    config = msgspec.toml.decode(path.read_bytes(), type=Config)
    folder = path.resolve().parent
    return replace(
        config,
        data_dir=str(folder / config.data_dir),
        chat=_resolve_digest_instructions(config.chat, folder),
        speech=_resolve_digest_instructions(config.speech, folder),
        notes=replace(config.notes, instructions_file=str(folder / config.notes.instructions_file)),
        answer=replace(config.answer, instructions_file=str(folder / config.answer.instructions_file)),
        channels=[_resolve_sources(channel, folder) for channel in config.channels],
    )
