from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from functools import partial

import httpx2

from wyndis_ai.assembly.state import web_mirror
from wyndis_ai.client.web import Web
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel, is_web_address
from wyndis_ai.sources.reader import Sources
from wyndis_ai.sources.web_mirror_service import WebMirrorService

_SECONDS_TO_WAIT_FOR_A_WEB_PAGE = 10


def sources(config: Config) -> Sources:
    return Sources(config.state, web_mirror(config))


def system_blocks_reader(config: Config, channel: Channel, instructions_file: str) -> Callable[[], list[str]]:
    """Reads the instructions and then the channel's knowledge, a block each, as they are at each call, so an edited
    prompt or a refreshed web page reaches the next request."""
    return partial(sources(config).texts, [instructions_file, *channel.knowledge_files])


def web_pages(channels: list[Channel]) -> list[str]:
    """Every web page that one of the channels lists as a source, each address once."""
    addresses = (source for channel in channels for source in channel.sources if is_web_address(source))
    return list(dict.fromkeys(addresses))


@asynccontextmanager
async def web_mirror_service(config: Config, channels: list[Channel]) -> AsyncGenerator[WebMirrorService]:
    """The channels' pages, on an HTTP client that is open until the block ends."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_WEB_PAGE) as http:
        yield WebMirrorService(
            web=Web(http),
            mirror=web_mirror(config),
            urls=web_pages(channels),
            seconds_between_refreshes=config.web_mirror.minutes_between_refreshes * 60,
        )


async def keep_mirroring_web_pages(config: Config) -> None:
    """Keeps refreshing the pages of every channel until cancelled."""
    async with web_mirror_service(config, config.channels) as service:
        await service.keep_refreshing()
