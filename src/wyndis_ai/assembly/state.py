from datetime import timedelta
from pathlib import Path

from wyndis_ai.answer.log import AnswerLog
from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.segments import Segments
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry, parse_chat_line
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.backup.manifest import Manifest
from wyndis_ai.state.backup.service import BackupService
from wyndis_ai.state.folder import State
from wyndis_ai.state.retention.service import RetentionService


def state(config: Config) -> State:
    """`<data_dir>/state`, in which every owner of files below gets a folder of its own."""
    return State(Path(config.data_dir) / "state")


def chat_segments(config: Config, channel: Channel) -> Segments[ChatEntry]:
    return Segments(state(config).folder(f"chat/{channel.name}"), parse_chat_line)


def speech_segments(config: Config, channel: Channel) -> Segments[SpeechEntry]:
    return Segments(state(config).folder(f"speech/{channel.name}"), SpeechEntry.parse)


def notes(config: Config, channel: Channel) -> Notes:
    return Notes(state(config).folder(f"notes/{channel.name}"), channel.zone_info)


def web_mirror(config: Config) -> WebMirror:
    return WebMirror(state(config).folder("web-mirror"))


def answer_log(config: Config) -> AnswerLog:
    return AnswerLog(state(config).folder("answers"))


def backup_service(config: Config) -> BackupService | None:
    """With a `[backup]` table, the state's backup on storage from the environment, its manifest beside the
    state at `<data_dir>/backup-manifest.json`."""
    if config.backup is None:
        return None
    return BackupService(
        state=state(config),
        storage=ObjectStorage.from_environment(),
        manifest=Manifest.load(Path(config.data_dir) / "backup-manifest.json"),
        seconds_between_uploads=config.backup.minutes_between_uploads * 60,
    )


def retention_service(config: Config) -> RetentionService | None:
    """With a `[retention]` table, what deletes old chat and speech of every channel and old answers."""
    if config.retention is None:
        return None
    chat = [chat_segments(config, channel) for channel in config.channels]
    speech = [speech_segments(config, channel) for channel in config.channels]
    return RetentionService(state(config), [*chat, *speech, answer_log(config)], timedelta(days=config.retention.days))
