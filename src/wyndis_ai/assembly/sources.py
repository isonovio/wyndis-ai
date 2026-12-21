from collections.abc import Callable
from functools import partial

import httpx2

from wyndis_ai.assembly.state import web_mirror
from wyndis_ai.client.web import Web
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.sources.reader import Sources, is_web_address
from wyndis_ai.sources.web_mirror_service import WebMirrorService

_SECONDS_TO_WAIT_FOR_A_WEB_PAGE = 10


def sources(config: Config) -> Sources:
    return Sources(web_mirror(config))


def knowledge_reader(config: Config, channel: Channel) -> Callable[[], list[str]]:
    """Reads the channel's knowledge as it is at each call, so a refreshed web page reaches the next request."""
    return partial(sources(config).texts, channel.knowledge_files)


def web_pages(config: Config) -> list[str]:
    """Every web page that a channel lists as a source, each address once: what the mirror keeps."""
    addresses = (source for channel in config.channels for source in channel.sources if is_web_address(source))
    return list(dict.fromkeys(addresses))


async def keep_mirroring_web_pages(config: Config) -> None:
    """Keeps refreshing the mirror, on an HTTP client of its own, until cancelled."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_A_WEB_PAGE) as http:
        await _web_mirror_service(config, Web(http)).keep_refreshing()


def _web_mirror_service(config: Config, web: Web) -> WebMirrorService:
    return WebMirrorService(
        web=web,
        mirror=web_mirror(config),
        urls=web_pages(config),
        seconds_between_refreshes=config.web_mirror.minutes_between_refreshes * 60,
    )
