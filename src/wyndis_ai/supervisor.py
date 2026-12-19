import asyncio
import logging
import signal
from datetime import timedelta
from pathlib import Path
from typing import Any, cast

import httpx2
from hypercorn.asyncio import serve  # pyright: ignore[reportUnknownVariableType]
from hypercorn.config import Config as HypercornConfig

from wyndis_ai.answer_log import AnswerLog
from wyndis_ai.answering import AnswerService
from wyndis_ai.capture import ChatCapture
from wyndis_ai.channel_prompt import ChannelPromptComposer
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.config import Channel, Config
from wyndis_ai.consolidation import ChatConsolidator
from wyndis_ai.digest import DigestComposer
from wyndis_ai.segments import Segments
from wyndis_ai.server import create_app

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15
_SECONDS_TO_WAIT_FOR_NIGHTBOT = 10


async def run_service(config: Config) -> None:
    stop_requested = asyncio.Event()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(stop_signal, stop_requested.set)
    claude = Claude.from_environment(config.claude)
    captures = [_chat_capture(config, channel) for channel in config.channels]
    channels_and_captures = zip(config.channels, captures, strict=True)
    consolidators = [_chat_consolidator(config, channel, capture, claude) for channel, capture in channels_and_captures]
    async with httpx2.AsyncClient(timeout=_SECONDS_TO_WAIT_FOR_NIGHTBOT) as http, asyncio.TaskGroup() as tasks:
        app = create_app(config, _answer_service(config, claude, Nightbot(http)))
        background = [
            *(tasks.create_task(capture.keep_downloading()) for capture in captures),
            *(tasks.create_task(consolidator.keep_consolidating()) for consolidator in consolidators),
        ]
        await serve(cast(Any, app), _listening_on(config.port), shutdown_trigger=stop_requested.wait)
        for task in background:
            task.cancel()


def _chat_capture(config: Config, channel: Channel) -> ChatCapture:
    segments = Segments(config.chat_folder(channel))
    return ChatCapture(channel.url, segments, _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD)


def _chat_consolidator(config: Config, channel: Channel, capture: ChatCapture, claude: Claude) -> ChatConsolidator:
    digest_composer = DigestComposer(
        instructions=Path(config.consolidation.instructions_file).read_text("utf-8").strip(),
        knowledge=channel.read_knowledge(),
        timezone=channel.zone_info,
    )
    return ChatConsolidator(
        channel_url=channel.url,
        segments=capture.segments,
        capture=capture,
        claude=claude,
        digest_composer=digest_composer,
        seconds_between_checks=config.consolidation.minutes_between_checks * 60,
        quiet_period=timedelta(minutes=config.consolidation.quiet_minutes),
    )


def _answer_service(config: Config, claude: Claude, nightbot: Nightbot) -> AnswerService:
    return AnswerService(
        prompt_composers={channel.name: ChannelPromptComposer(config, channel) for channel in config.channels},
        claude=claude,
        nightbot=nightbot,
        answer_log=AnswerLog(config.answers_folder),
        max_answers_per_day=config.max_answers_per_day,
    )


def _listening_on(port: int) -> HypercornConfig:
    hypercorn_config = HypercornConfig()
    hypercorn_config.bind = [f"[::]:{port}"]
    hypercorn_config.errorlog = logging.getLogger("hypercorn")
    return hypercorn_config
