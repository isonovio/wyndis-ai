from typing import Annotated

import msgspec
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from wyndis_ai.answer.service import AnswerService
from wyndis_ai.core.channel import Channel
from wyndis_ai.core.twitch_user import TwitchUser

_LONGEST_TWITCH_MESSAGE = 500


class _AskRequest(msgspec.Struct):
    """The body of `POST /ask`, which names the channel by its Twitch login."""

    twitch_channel: str
    asker: TwitchUser
    question: Annotated[str, msgspec.Meta(max_length=_LONGEST_TWITCH_MESSAGE)]
    response_url: str


def ask_route(channels: list[Channel], answer_service: AnswerService) -> Route:
    """`POST /ask` replies 202 at once and answers in a background task once the response is sent."""
    channels_by_twitch_login = {channel.twitch_login: channel for channel in channels}

    async def ask(request: Request) -> Response:
        try:
            asked = msgspec.json.decode(await request.body(), type=_AskRequest)
        except msgspec.DecodeError as error:
            return PlainTextResponse(str(error), 400)
        channel = channels_by_twitch_login.get(asked.twitch_channel.casefold())
        if channel is None:
            return PlainTextResponse(f"Unknown Twitch channel: {asked.twitch_channel}", 404)
        answer = BackgroundTask(answer_service.answer, channel.name, asked.asker, asked.question, asked.response_url)
        return Response(status_code=202, background=answer)

    return Route("/ask", ask, methods=["POST"])
