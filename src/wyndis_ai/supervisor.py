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
from wyndis_ai.backup.manifest import Manifest
from wyndis_ai.backup.service import BackupService
from wyndis_ai.channel import Channel
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.closing import ChatClosingRule
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.cloudflare_whisper import CloudflareWhisper
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.client.transcription import Transcriber, Utterance
from wyndis_ai.client.web import Web
from wyndis_ai.config import Config
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segments
from wyndis_ai.notes.extraction import StatementExtractor
from wyndis_ai.notes.store import Notes
from wyndis_ai.server import create_app, keep_serving
from wyndis_ai.web_mirror.service import WebMirrorService
from wyndis_ai.web_mirror.store import WebMirror

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15
_SECONDS_TO_WAIT_FOR_NIGHTBOT = 10
_SECONDS_TO_WAIT_FOR_A_WEB_PAGE = 10
_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT = 60

type _Job = Callable[[], Coroutine[None, None, None]]


async def run_service(config: Config) -> None:
    jobs = _capture_and_answer_jobs(config, Claude.from_environment(config.claude))
    if config.web_pages:
        jobs.append(partial(_keep_mirroring_web_pages, config))
    backup = _backup_service(config)
    if backup:
        await backup.restore_missing_files()
        jobs.append(backup.keep_uploading)
    await _run_until_a_stop_signal(jobs)
    if backup:
        await backup.upload_changed_files()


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


def _capture_and_answer_jobs(config: Config, claude: Claude) -> list[_Job]:
    captures = {channel.name: _chat_capture(config, channel) for channel in config.channels}
    consolidators = [_chat_consolidator(config, channel, captures[channel.name], claude) for channel in config.channels]
    return [
        *(capture.keep_downloading for capture in captures.values()),
        *(consolidator.keep_consolidating for consolidator in consolidators),
        partial(_answer_questions, config, captures, claude),
    ]


async def _answer_questions(config: Config, captures: dict[str, ChatCapture], claude: Claude) -> None:
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_NIGHTBOT) as http:
        answer_service = _answer_service(config, captures, claude, Nightbot(http))
        await keep_serving(create_app(config.channels, answer_service), config.server.port)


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


def _backup_service(config: Config) -> BackupService | None:
    if config.backup is None:
        return None
    return BackupService(
        data_folder=Path(config.data_dir),
        storage=ObjectStorage.from_environment(),
        manifest=Manifest.load(config.backup_manifest_file),
        seconds_between_uploads=config.backup.minutes_between_uploads * 60,
    )


def _chat_capture(config: Config, channel: Channel) -> ChatCapture:
    segments = Segments(config.chat_folder(channel), ChatMessage.parse)
    return ChatCapture(channel.url, segments, _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD)


def _chat_consolidator(
    config: Config, channel: Channel, capture: ChatCapture, claude: Claude
) -> Consolidator[ChatMessage]:
    return Consolidator(
        segments=capture.segments,
        closing_rule=ChatClosingRule(channel.url, timedelta(minutes=config.chat.quiet_minutes)),
        capture=capture,
        memory=_chat_memory(config, channel, capture.segments, claude),
        seconds_between_checks=config.chat.minutes_between_checks * 60,
    )


def _chat_memory(config: Config, channel: Channel, segments: Segments[ChatMessage], claude: Claude) -> ChatMemory:
    digest_instructions = Path(config.chat.digest_instructions_file).read_text("utf-8").strip()
    notes_instructions = Path(config.notes.instructions_file).read_text("utf-8").strip()
    knowledge = channel.read_knowledge()
    return ChatMemory(
        segments=segments,
        notes=Notes(config.notes_folder(channel), channel.zone_info),
        claude=claude,
        digest_composer=DigestComposer(digest_instructions, knowledge, channel.zone_info),
        statement_extractor=StatementExtractor(notes_instructions, knowledge, channel.zone_info),
    )


def _answer_service(
    config: Config, captures: dict[str, ChatCapture], claude: Claude, nightbot: Nightbot
) -> AnswerService:
    prompt_composers = {
        channel.name: ChannelPromptComposer(
            config.answer,
            channel,
            captures[channel.name].segments,
            Notes(config.notes_folder(channel), channel.zone_info),
            WebMirror(config.web_mirror_folder),
        )
        for channel in config.channels
    }
    return AnswerService(
        prompt_composers=prompt_composers,
        claude=claude,
        nightbot=nightbot,
        answer_log=AnswerLog(config.answers_folder),
        max_answers_per_day=config.answer.max_answers_per_day,
    )
