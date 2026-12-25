from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta

from wyndis_ai.alerts.service import AlertService
from wyndis_ai.assembly.clients import Clients
from wyndis_ai.config import Config


@asynccontextmanager
async def alert_service(config: Config, clients: Clients) -> AsyncGenerator[AlertService | None]:
    """With an `[alerts]` table, the alerts on Discord, listening until the block ends."""
    if config.alerts is None:
        yield None
        return
    service = AlertService(clients.discord, timedelta(minutes=config.alerts.minutes_between_repeats))
    async with service.listening():
        yield service
