from typing import Annotated

import msgspec
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from wyndis_ai.answering import AnswerService
from wyndis_ai.config import Config

_LONGEST_TWITCH_MESSAGE = 500


class _Question(msgspec.Struct):
    twitch_channel: str
    asker: str
    question: Annotated[str, msgspec.Meta(max_length=_LONGEST_TWITCH_MESSAGE)]
    response_url: str


def create_app(config: Config, answer_service: AnswerService) -> Starlette:
    async def ask(request: Request) -> Response:
        try:
            asked = msgspec.json.decode(await request.body(), type=_Question)
        except msgspec.DecodeError as error:
            return PlainTextResponse(str(error), 400)
        channel = config.channel_with_twitch_login(asked.twitch_channel)
        if channel is None:
            return PlainTextResponse(f"Unknown Twitch channel: {asked.twitch_channel}", 404)
        answer = BackgroundTask(answer_service.answer, channel.name, asked.asker, asked.question, asked.response_url)
        return Response(status_code=202, background=answer)

    return Starlette(routes=[Route("/ask", ask, methods=["POST"])])
