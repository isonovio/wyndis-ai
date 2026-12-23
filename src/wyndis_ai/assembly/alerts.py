from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx2

from wyndis_ai.alerts.service import AlertService
from wyndis_ai.client.discord import DiscordWebhook
from wyndis_ai.config import Config

_SECONDS_TO_WAIT_FOR_DISCORD = 10


@asynccontextmanager
async def alert_service(config: Config) -> AsyncGenerator[AlertService | None]:
    """With an `[alerts]` table, the alerts on Discord's webhook from the environment, listening until the block
    ends."""
    if config.alerts is None:
        yield None
        return
    time_between_repeats = timedelta(minutes=config.alerts.minutes_between_repeats)
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_DISCORD) as http:
        service = AlertService(DiscordWebhook.from_environment(http), time_between_repeats)
        async with service.listening():
            yield service
