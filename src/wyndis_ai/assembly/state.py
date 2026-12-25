from datetime import timedelta

from wyndis_ai.answer.log import AnswerLog
from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.segments import Segments
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry, parse_chat_line
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.backup.manifest import Manifest
from wyndis_ai.state.backup.service import BackupService
from wyndis_ai.state.folder import State
from wyndis_ai.state.retention.service import RetentionService


def chat_segments(config: Config, community: Community, channel: Channel) -> Segments[ChatEntry]:
    return Segments(config.state.folder(f"chat/{community.name}/{channel.name}"), parse_chat_line)


def speech_segments(config: Config, community: Community, channel: Channel) -> Segments[SpeechEntry]:
    return Segments(config.state.folder(f"speech/{community.name}/{channel.name}"), SpeechEntry.parse)


def notes(config: Config, community: Community) -> Notes:
    return Notes(
        folder=config.state.folder(f"notes/{community.name}"),
        timezone=community.zone_info,
        max_community_characters=config.notes.max_community_characters,
    )


def web_mirror(config: Config) -> WebMirror:
    return WebMirror(config.state.folder("web-mirror"))


def answer_log(config: Config) -> AnswerLog:
    return AnswerLog(config.state.folder("answers"))


def backup_service(state: State, config: BackupConfig) -> BackupService:
    """The state's backup on storage from the environment, its manifest beside the state in
    `backup-manifest.json`."""
    return BackupService(
        state=state,
        storage=ObjectStorage.from_environment(),
        manifest=Manifest.load(state.root.with_name("backup-manifest.json")),
        seconds_between_uploads=config.minutes_between_uploads * 60,
    )


def retention_service(config: Config) -> RetentionService | None:
    """With a `[retention]` table, what deletes old chat and speech of every channel and old answers."""
    if config.retention is None:
        return None
    chat = [chat_segments(config, community, channel) for community, channel in config.channels()]
    speech = [speech_segments(config, community, channel) for community, channel in config.channels()]
    return RetentionService(config.state, [*chat, *speech, answer_log(config)], timedelta(days=config.retention.days))
