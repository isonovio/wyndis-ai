import httpx2

from wyndis_ai.answer.channel_prompt import ChannelPromptComposer
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.assembly.sources import sources
from wyndis_ai.assembly.state import answer_log, chat_segments, notes, speech_segments
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.server.ask import ask_route
from wyndis_ai.server.http import create_app, keep_serving

_SECONDS_TO_WAIT_FOR_NIGHTBOT = 10


def channel_prompt_composer(config: Config, channel: Channel) -> ChannelPromptComposer:
    return ChannelPromptComposer(
        config=config.answer,
        channel=channel,
        chat_segments=chat_segments(config, channel),
        speech_segments=speech_segments(config, channel),
        notes=notes(config, channel),
        sources=sources(config),
    )


async def answer_questions(config: Config, claude: Claude) -> None:
    """Serves `POST /ask` and posts the answers through Nightbot, on an HTTP client of its own, until
    cancelled."""
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_NIGHTBOT) as http:
        answer_service = _answer_service(config, claude, Nightbot(http))
        await keep_serving(create_app([ask_route(config.channels, answer_service)]), config.server.port)


def _answer_service(config: Config, claude: Claude, nightbot: Nightbot) -> AnswerService:
    prompt_composers = {channel.name: channel_prompt_composer(config, channel) for channel in config.channels}
    return AnswerService(
        prompt_composers=prompt_composers,
        claude=claude,
        nightbot=nightbot,
        answer_log=answer_log(config),
        max_answers_per_day=config.answer.max_answers_per_day,
    )
