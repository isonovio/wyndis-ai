from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial

from wyndis_ai.assembly.alerts import alert_service
from wyndis_ai.assembly.answer import keep_serving_answers
from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.community import community_service
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.sources import web_mirror_service, web_pages
from wyndis_ai.assembly.state import backup_service, retention_service
from wyndis_ai.config import Config
from wyndis_ai.state.backup.service import BackupService


@dataclass(frozen=True)
class Service:
    """The service as built from the config: jobs that each run until cancelled, and the backup, if there is
    one, whose restore, uploads and last upload are for the caller to order around them."""

    jobs: list[Job]
    backup: BackupService | None


@asynccontextmanager
async def assemble(config: Config, clients: Clients) -> AsyncGenerator[Service]:
    """Builds the service; missing credentials raise before any job runs. The alerts come first, and listen until the
    block ends, so that they report what goes wrong with the rest."""
    async with alert_service(config, clients) as alerts:
        communities = [community_service(config, community, clients) for community in config.communities]
        jobs = [job for community in communities for job in community.jobs()]
        jobs.append(partial(keep_serving_answers, config, [community.answer_service for community in communities]))
        if web_pages(config.communities):
            jobs.append(web_mirror_service(config, config.communities, clients.web).keep_refreshing)
        if retention := retention_service(config):
            jobs.append(retention.keep_deleting)
        if alerts:
            jobs.append(alerts.keep_posting)
        backup = backup_service(config.state, config.backup, clients.object_storage) if config.backup else None
        yield Service(jobs, backup)
