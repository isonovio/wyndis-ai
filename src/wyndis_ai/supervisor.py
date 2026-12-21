import asyncio
import signal
from collections.abc import Callable, Coroutine
from datetime import timedelta
from functools import partial
from pathlib import Path

import httpx2

from wyndis_ai.answer.channel_prompt import ChannelPromptComposer
from wyndis_ai.answer.log import AnswerLog
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.cloudflare_whisper import CloudflareWhisper
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.client.transcription import Transcriber, Utterance
from wyndis_ai.client.web import Web
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.closing import QuietOfflineClosingRule
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segments
from wyndis_ai.notes.extraction import StatementExtractor
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatMessage
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.server.ask import ask_route
from wyndis_ai.server.http import create_app, keep_serving
from wyndis_ai.speech.capture import SpeechCapture
from wyndis_ai.speech.memory import SpeechMemory
from wyndis_ai.state.backup.manifest import Manifest
from wyndis_ai.state.backup.service import BackupService
from wyndis_ai.state.lock import MemoryLock
from wyndis_ai.state.review import ImportedPush, MemoryFiles, MemoryImporter, ReviewPush
from wyndis_ai.state.web_mirror.service import WebMirrorService
from wyndis_ai.state.web_mirror.sources import Sources
from wyndis_ai.state.web_mirror.store import WebMirror

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15
_SECONDS_OF_AUDIO_PER_CHUNK = 30
_SECONDS_BEFORE_REOPENING_AN_AUDIO_STREAM = 15
_SECONDS_TO_WAIT_FOR_NIGHTBOT = 10
_SECONDS_TO_WAIT_FOR_A_WEB_PAGE = 10
_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT = 60

type _Job = Callable[[], Coroutine[None, None, None]]


async def run_service(config: Config) -> None:
    claude = Claude.from_environment(config.claude)
    memory_lock = MemoryLock(config.memory_lock_file)
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT) as http:
        jobs = _capture_and_answer_jobs(config, claude, _transcriber(http), memory_lock)
        if config.web_pages:
            jobs.append(partial(_keep_mirroring_web_pages, config))
        backup = _backup_service(config, memory_lock)
        if backup:
            await backup.restore_missing_files()
            jobs.append(backup.keep_uploading)
        await _run_until_a_stop_signal(jobs)
        if backup:
            await backup.upload_changed_files()


async def import_review_push(config: Config, folder: Path) -> ImportedPush:
    importer = MemoryImporter(
        memory_files=_memory_files(config),
        memory_lock=MemoryLock(config.memory_lock_file),
        storage=ObjectStorage.from_environment() if config.backup else None,
    )
    return await importer.import_push(ReviewPush.read(folder))


async def transcribe_file(audio_file: Path) -> list[Utterance]:
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT) as http:
        return await _transcriber(http).transcribe(audio_file)


async def _run_until_a_stop_signal(jobs: list[_Job]) -> None:
    stop_requested = asyncio.Event()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(stop_signal, stop_requested.set)
    async with asyncio.TaskGroup() as tasks:
        running = [tasks.create_task(job()) for job in jobs]
        await stop_requested.wait()
        for task in running:
            task.cancel()


def _capture_and_answer_jobs(
    config: Config, claude: Claude, transcriber: Transcriber, memory_lock: MemoryLock
) -> list[_Job]:
    chat_captures = {channel.name: _chat_capture(config, channel) for channel in config.channels}
    speech_captures = {channel.name: _speech_capture(config, channel, transcriber) for channel in config.channels}
    chat_consolidators = [
        _chat_consolidator(
            config, channel, chat_captures[channel.name], speech_captures[channel.name], claude, memory_lock
        )
        for channel in config.channels
    ]
    speech_consolidators = [
        _speech_consolidator(config, channel, speech_captures[channel.name], claude, memory_lock)
        for channel in config.channels
    ]
    return [
        *(capture.keep_downloading for capture in chat_captures.values()),
        *(capture.keep_capturing for capture in speech_captures.values()),
        *(consolidator.keep_consolidating for consolidator in chat_consolidators),
        *(consolidator.keep_consolidating for consolidator in speech_consolidators),
        partial(_answer_questions, config, claude),
    ]


async def _answer_questions(config: Config, claude: Claude) -> None:
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_NIGHTBOT) as http:
        answer_service = _answer_service(config, claude, Nightbot(http))
        await keep_serving(create_app([ask_route(config.channels, answer_service)]), config.server.port)


async def _keep_mirroring_web_pages(config: Config) -> None:
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_WEB_PAGE) as http:
        await _web_mirror_service(config, Web(http)).keep_refreshing()


def _web_mirror_service(config: Config, web: Web) -> WebMirrorService:
    return WebMirrorService(
        web=web,
        mirror=WebMirror(config.web_mirror_folder),
        urls=config.web_pages,
        seconds_between_refreshes=config.web_mirror.minutes_between_refreshes * 60,
    )


def _transcriber(http: httpx2.AsyncClient) -> Transcriber:
    return CloudflareWhisper.from_environment(http)


def _backup_service(config: Config, memory_lock: MemoryLock) -> BackupService | None:
    if config.backup is None:
        return None
    return BackupService(
        data_folder=Path(config.data_dir),
        storage=ObjectStorage.from_environment(),
        manifest=Manifest.load(config.backup_manifest_file),
        memory_lock=memory_lock,
        seconds_between_uploads=config.backup.minutes_between_uploads * 60,
    )


def _memory_files(config: Config) -> MemoryFiles:
    digest_files = (
        segments.digest_file
        for channel in config.channels
        for segments in (_chat_segments(config, channel), _speech_segments(config, channel))
    )
    return MemoryFiles(
        data_folder=Path(config.data_dir),
        digest_files=frozenset(digest_files),
        notes_folders=frozenset(config.notes_folder(channel) for channel in config.channels),
    )


def _sources(config: Config) -> Sources:
    return Sources(WebMirror(config.web_mirror_folder))


def _chat_segments(config: Config, channel: Channel) -> Segments[ChatMessage]:
    return Segments(config.chat_folder(channel), ChatMessage.parse)


def _speech_segments(config: Config, channel: Channel) -> Segments[SpeechEntry]:
    return Segments(config.speech_folder(channel), SpeechEntry.parse)


def _chat_capture(config: Config, channel: Channel) -> ChatCapture:
    return ChatCapture(channel.url, _chat_segments(config, channel), _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD)


def _speech_capture(config: Config, channel: Channel, transcriber: Transcriber) -> SpeechCapture:
    return SpeechCapture(
        channel_url=channel.url,
        segments=_speech_segments(config, channel),
        transcriber=transcriber,
        seconds_per_chunk=_SECONDS_OF_AUDIO_PER_CHUNK,
        seconds_before_restart=_SECONDS_BEFORE_REOPENING_AN_AUDIO_STREAM,
    )


def _chat_consolidator(
    config: Config,
    channel: Channel,
    chat_capture: ChatCapture,
    speech_capture: SpeechCapture,
    claude: Claude,
    memory_lock: MemoryLock,
) -> Consolidator[ChatMessage]:
    return Consolidator(
        segments=chat_capture.segments,
        closing_rule=_closing_rule(config.chat, speech_capture),
        capture=chat_capture,
        memory=_chat_memory(config, channel, chat_capture.segments, claude),
        memory_lock=memory_lock,
        seconds_between_checks=config.chat.minutes_between_checks * 60,
    )


def _speech_consolidator(
    config: Config, channel: Channel, speech_capture: SpeechCapture, claude: Claude, memory_lock: MemoryLock
) -> Consolidator[SpeechEntry]:
    return Consolidator(
        segments=speech_capture.segments,
        closing_rule=_closing_rule(config.speech, speech_capture),
        capture=speech_capture,
        memory=_speech_memory(config, channel, speech_capture.segments, claude),
        memory_lock=memory_lock,
        seconds_between_checks=config.speech.minutes_between_checks * 60,
    )


def _closing_rule(journal: JournalConfig, speech_capture: SpeechCapture) -> QuietOfflineClosingRule:
    return QuietOfflineClosingRule(timedelta(minutes=journal.quiet_minutes), lambda: speech_capture.is_live)


def _chat_memory(config: Config, channel: Channel, segments: Segments[ChatMessage], claude: Claude) -> ChatMemory:
    digest_instructions = Path(config.chat.digest_instructions_file).read_text("utf-8").strip()
    notes_instructions = Path(config.notes.instructions_file).read_text("utf-8").strip()
    read_knowledge = partial(_sources(config).texts, channel.knowledge_files)
    return ChatMemory(
        segments=segments,
        notes=Notes(config.notes_folder(channel), channel.zone_info),
        claude=claude,
        digest_composer=DigestComposer(digest_instructions, read_knowledge, channel.zone_info),
        statement_extractor=StatementExtractor(notes_instructions, read_knowledge, channel.zone_info),
    )


def _speech_memory(config: Config, channel: Channel, segments: Segments[SpeechEntry], claude: Claude) -> SpeechMemory:
    digest_instructions = Path(config.speech.digest_instructions_file).read_text("utf-8").strip()
    read_knowledge = partial(_sources(config).texts, channel.knowledge_files)
    digest_composer = DigestComposer(digest_instructions, read_knowledge, channel.zone_info)
    return SpeechMemory(segments, claude, digest_composer)


def channel_prompt_composer(config: Config, channel: Channel) -> ChannelPromptComposer:
    return ChannelPromptComposer(
        config=config.answer,
        channel=channel,
        chat_segments=_chat_segments(config, channel),
        speech_segments=_speech_segments(config, channel),
        notes=Notes(config.notes_folder(channel), channel.zone_info),
        sources=_sources(config),
    )


def _answer_service(config: Config, claude: Claude, nightbot: Nightbot) -> AnswerService:
    prompt_composers = {channel.name: channel_prompt_composer(config, channel) for channel in config.channels}
    return AnswerService(
        prompt_composers=prompt_composers,
        claude=claude,
        nightbot=nightbot,
        answer_log=AnswerLog(config.answers_folder),
        max_answers_per_day=config.answer.max_answers_per_day,
    )
