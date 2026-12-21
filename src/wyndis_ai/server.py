import asyncio
import logging
from dataclasses import dataclass
from typing import Annotated, Any, cast

import msgspec
from hypercorn.asyncio import serve  # pyright: ignore[reportUnknownVariableType]
from hypercorn.config import Config as HypercornConfig
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from wyndis_ai.answer.service import AnswerService
from wyndis_ai.core.channel import Channel

_LONGEST_TWITCH_MESSAGE = 500
_Port = Annotated[int, msgspec.Meta(gt=0, lt=65536)]


@dataclass(frozen=True)
class ServerConfig:
    port: _Port = 8080


class _Question(msgspec.Struct):
    twitch_channel: str
    asker: str
    question: Annotated[str, msgspec.Meta(max_length=_LONGEST_TWITCH_MESSAGE)]
    response_url: str


def create_app(channels: list[Channel], answer_service: AnswerService) -> Starlette:
    channels_by_twitch_login = {channel.twitch_login: channel for channel in channels}

    async def ask(request: Request) -> Response:
        try:
            asked = msgspec.json.decode(await request.body(), type=_Question)
        except msgspec.DecodeError as error:
            return PlainTextResponse(str(error), 400)
        channel = channels_by_twitch_login.get(asked.twitch_channel.casefold())
        if channel is None:
            return PlainTextResponse(f"Unknown Twitch channel: {asked.twitch_channel}", 404)
        answer = BackgroundTask(answer_service.answer, channel.name, asked.asker, asked.question, asked.response_url)
        return Response(status_code=202, background=answer)

    return Starlette(routes=[Route("/ask", ask, methods=["POST"])])


async def _never() -> None:
    await asyncio.Event().wait()


async def keep_serving(app: Starlette, port: int) -> None:
    hypercorn_config = HypercornConfig()
    hypercorn_config.bind = [f"[::]:{port}"]
    hypercorn_config.errorlog = logging.getLogger("hypercorn")
    # Given any trigger, Hypercorn leaves the signal handlers alone; cancelling this stops it just as gracefully.
    await serve(cast(Any, app), hypercorn_config, shutdown_trigger=_never)
