from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2

from wyndis_ai.answer.channel_prompt import ChannelPromptComposer
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.assembly.sources import sources
from wyndis_ai.assembly.state import answer_log, chat_segments, notes, speech_segments
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.stream_watch import StreamWatch
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.server.ask import ask_route
from wyndis_ai.server.http import create_app, keep_serving

_SECONDS_TO_WAIT_FOR_NIGHTBOT = 10


@asynccontextmanager
async def nightbot() -> AsyncGenerator[Nightbot]:
    """Nightbot on an HTTP client that is open until the block ends."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_NIGHTBOT) as http:
        yield Nightbot(http)


def channel_prompt_composer(config: Config, community: Community, channel: Channel) -> ChannelPromptComposer:
    return ChannelPromptComposer(
        config=config.answer,
        community=community,
        channel=channel,
        chat_segments=chat_segments(config, community, channel),
        speech_segments=speech_segments(config, community, channel),
        notes=notes(config, community),
        sources=sources(config),
    )


def answer_service(
    config: Config,
    community: Community,
    channel: Channel,
    stream_watch: StreamWatch,
    claude: Claude,
    cache_keeper: CacheKeeper,
    nightbot: Nightbot,
) -> AnswerService:
    return AnswerService(
        channel=channel,
        stream_watch=stream_watch,
        prompt_composer=channel_prompt_composer(config, community, channel),
        claude=claude,
        cache_keeper=cache_keeper,
        nightbot=nightbot,
        answer_log=answer_log(config),
        max_answers_per_day=config.answer.max_answers_per_day,
    )


async def keep_serving_answers(config: Config, answer_services: list[AnswerService]) -> None:
    await keep_serving(create_app([ask_route(answer_services)]), config.server.port)
