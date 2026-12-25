from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial

from wyndis_ai.assembly.alerts import alert_service
from wyndis_ai.assembly.answer import keep_serving_answers, nightbot
from wyndis_ai.assembly.community import community_service
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.sources import keep_mirroring_web_pages, web_pages
from wyndis_ai.assembly.speech import transcriber
from wyndis_ai.assembly.state import backup_service, retention_service
from wyndis_ai.assembly.stream import twitch
from wyndis_ai.config import Config
from wyndis_ai.state.backup.service import BackupService


@dataclass(frozen=True)
class Service:
    """The service as built from the config: jobs that each run until cancelled, and the backup, if there is
    one, whose restore, uploads and last upload are for the caller to order around them."""

    jobs: list[Job]
    backup: BackupService | None


@asynccontextmanager
async def assemble(config: Config) -> AsyncGenerator[Service]:
    """Builds the service, with the clients its jobs share open until the block ends; missing credentials raise
    before any job runs. The alerts come first, so that they report what goes wrong with the rest."""
    async with (
        alert_service(config) as alerts,
        transcriber() as speech_transcriber,
        nightbot() as nightbot_client,
        twitch() as twitch_client,
    ):
        communities = [
            community_service(config, community, speech_transcriber, nightbot_client, twitch_client)
            for community in config.communities
        ]
        jobs = [job for community in communities for job in community.jobs()]
        answer_services = [channel.answer_service for community in communities for channel in community.channels]
        jobs.append(partial(keep_serving_answers, config, answer_services))
        if web_pages(config.communities):
            jobs.append(partial(keep_mirroring_web_pages, config))
        if retention := retention_service(config):
            jobs.append(retention.keep_deleting)
        if alerts:
            jobs.append(alerts.keep_posting)
        yield Service(jobs, backup_service(config.state, config.backup) if config.backup else None)
