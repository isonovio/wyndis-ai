from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import cached_property

import httpx2

from wyndis_ai.client.claude import Claude, ClaudeConfig
from wyndis_ai.client.cloudflare_whisper import CloudflareWhisper
from wyndis_ai.client.discord import DiscordWebhook
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.object_storage import ObjectStorage
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.client.web import Web

_SECONDS_TO_WAIT_FOR_A_REPLY = 10


@dataclass(frozen=True)
class Clients:
    """The services on the network, each built from the environment when it is first asked for, so that only what is
    used needs its credentials."""

    http: httpx2.AsyncClient

    def claude(self, config: ClaudeConfig) -> Claude:
        return Claude.from_environment(config)

    @cached_property
    def discord(self) -> DiscordWebhook:
        return DiscordWebhook.from_environment(self.http)

    @cached_property
    def nightbot(self) -> Nightbot:
        return Nightbot(self.http)

    @cached_property
    def object_storage(self) -> ObjectStorage:
        return ObjectStorage.from_environment()

    @cached_property
    def transcriber(self) -> Transcriber:
        """The one place where the provider is chosen."""
        return CloudflareWhisper.from_environment(self.http)

    @cached_property
    def twitch(self) -> Twitch:
        return Twitch.from_environment(self.http)

    @cached_property
    def web(self) -> Web:
        return Web(self.http)


@asynccontextmanager
async def open_clients() -> AsyncGenerator[Clients]:
    """The clients, on one HTTP client that is open until the block ends."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_REPLY) as http:
        yield Clients(http)
