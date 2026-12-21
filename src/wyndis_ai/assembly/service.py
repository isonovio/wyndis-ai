from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial

from wyndis_ai.assembly.answer import answer_questions
from wyndis_ai.assembly.chat import chat_capture, chat_consolidator
from wyndis_ai.assembly.sources import keep_mirroring_web_pages, web_pages
from wyndis_ai.assembly.speech import speech_capture, speech_consolidator, transcriber
from wyndis_ai.assembly.state import backup_service
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.state.backup.service import BackupService

type Job = Callable[[], Coroutine[None, None, None]]


@dataclass(frozen=True)
class Service:
    """The service as built from the config: jobs that each run until cancelled, and the backup, if there is
    one, whose restore, uploads and last upload are for the caller to order around them."""

    jobs: list[Job]
    backup: BackupService | None


@asynccontextmanager
async def assemble(config: Config) -> AsyncGenerator[Service]:
    """Builds the service, with the clients its jobs share open until the block ends; missing credentials raise
    before anything is built."""
    claude = Claude.from_environment(config.claude)
    async with transcriber() as speech_transcriber:
        channel_jobs = [
            job for channel in config.channels for job in _jobs_of_channel(config, channel, claude, speech_transcriber)
        ]
        jobs = [*channel_jobs, partial(answer_questions, config, claude)]
        if web_pages(config):
            jobs.append(partial(keep_mirroring_web_pages, config))
        yield Service(jobs, backup_service(config))


def _jobs_of_channel(config: Config, channel: Channel, claude: Claude, speech_transcriber: Transcriber) -> list[Job]:
    """A channel's two captures and the consolidator of each."""
    chat = chat_capture(config, channel)
    speech = speech_capture(config, channel, speech_transcriber)
    return [
        chat.keep_downloading,
        speech.keep_capturing,
        chat_consolidator(config, channel, chat, speech, claude).keep_consolidating,
        speech_consolidator(config, channel, speech, claude).keep_consolidating,
    ]
