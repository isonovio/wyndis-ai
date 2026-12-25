from collections.abc import Callable
from functools import partial

from wyndis_ai.assembly.state import web_mirror
from wyndis_ai.client.web import Web
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community, is_web_address
from wyndis_ai.sources.reader import Sources
from wyndis_ai.sources.web_mirror_service import WebMirrorService


def sources(config: Config) -> Sources:
    return Sources(config.state, web_mirror(config))


def system_blocks_reader(
    config: Config, community: Community, channel: Channel, instructions_file: str
) -> Callable[[], list[str]]:
    """Reads them as they are at each call, so an edited prompt or a refreshed web page reaches the next request."""
    return partial(sources(config).system_blocks_of_channel, instructions_file, community, channel)


def web_pages(communities: list[Community]) -> list[str]:
    """Every web page that one of the communities lists as a source, each address once."""
    addresses = (source for community in communities for source in community.sources if is_web_address(source))
    return list(dict.fromkeys(addresses))


def web_mirror_service(config: Config, communities: list[Community], web: Web) -> WebMirrorService:
    return WebMirrorService(
        web=web,
        mirror=web_mirror(config),
        urls=web_pages(communities),
        seconds_between_refreshes=config.web_mirror.minutes_between_refreshes * 60,
    )
