import asyncio
import logging
import signal
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import httpx2
from hypercorn.asyncio import serve  # pyright: ignore[reportUnknownVariableType]
from hypercorn.config import Config as HypercornConfig

from wyndis_ai.answer.channel_prompt import ChannelPromptComposer
from wyndis_ai.answer.log import AnswerLog
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.channel import Channel
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.consolidation import ChatConsolidator
from wyndis_ai.chat.digest import DigestComposer
from wyndis_ai.chat.segments import Segments
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.config import Config
from wyndis_ai.server import create_app

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15
_SECONDS_TO_WAIT_FOR_NIGHTBOT = 10


async def run_service(config: Config) -> None:
    stop_requested = asyncio.Event()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(stop_signal, stop_requested.set)
    claude = Claude.from_environment(config.claude)
    captures = {channel.name: _chat_capture(config, channel) for channel in config.channels}
    consolidators = [_chat_consolidator(config, channel, captures[channel.name], claude) for channel in config.channels]
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_NIGHTBOT) as http, asyncio.TaskGroup() as tasks:
        app = create_app(config.channels, _answer_service(config, captures, claude, Nightbot(http)))
        background = [
            *(tasks.create_task(capture.keep_downloading()) for capture in captures.values()),
            *(tasks.create_task(consolidator.keep_consolidating()) for consolidator in consolidators),
        ]
        await serve(cast(Any, app), _listening_on(config.server.port), shutdown_trigger=stop_requested.wait)
        for task in background:
            task.cancel()


def _chat_capture(config: Config, channel: Channel) -> ChatCapture:
    segments = Segments(config.chat_folder(channel))
    return ChatCapture(channel.url, segments, _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD)


def _chat_consolidator(config: Config, channel: Channel, capture: ChatCapture, claude: Claude) -> ChatConsolidator:
    digest_composer = DigestComposer(
        instructions=Path(config.chat.digest_instructions_file).read_text("utf-8").strip(),
        knowledge=channel.read_knowledge(),
        timezone=channel.zone_info,
    )
    return ChatConsolidator(
        channel_url=channel.url,
        segments=capture.segments,
        capture=capture,
        claude=claude,
        digest_composer=digest_composer,
        seconds_between_checks=config.chat.minutes_between_checks * 60,
        quiet_period=timedelta(minutes=config.chat.quiet_minutes),
    )


def _answer_service(
    config: Config, captures: dict[str, ChatCapture], claude: Claude, nightbot: Nightbot
) -> AnswerService:
    prompt_composers = {
        channel.name: ChannelPromptComposer(config.answer, channel, captures[channel.name].segments)
        for channel in config.channels
    }
    return AnswerService(
        prompt_composers=prompt_composers,
        claude=claude,
        nightbot=nightbot,
        answer_log=AnswerLog(config.answers_folder),
        max_answers_per_day=config.answer.max_answers_per_day,
    )


def _listening_on(port: int) -> HypercornConfig:
    hypercorn_config = HypercornConfig()
    hypercorn_config.bind = [f"[::]:{port}"]
    hypercorn_config.errorlog = logging.getLogger("hypercorn")
    return hypercorn_config
