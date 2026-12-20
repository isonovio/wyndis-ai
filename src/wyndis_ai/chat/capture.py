import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import NoReturn

from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.client import chat_downloader
from wyndis_ai.journal.segments import Segment, Segments

_LOG = logging.getLogger(__name__)


async def _cancel_and_wait(task: asyncio.Task[int]) -> None:
    task.cancel()
    await asyncio.wait([task])


@dataclass
class ChatCapture:
    channel_url: str
    segments: Segments[ChatMessage]
    seconds_before_restart: float
    _download: asyncio.Task[int] | None = field(default=None, init=False, repr=False)

    async def keep_downloading(self) -> NoReturn:
        while True:
            segment = self._newest_or_first_segment()
            exit_code = await self._download_into(segment)
            if exit_code is not None:
                _LOG.warning("%s: chat-downloader exited (%s); restarting", self.channel_url, exit_code)
                await asyncio.sleep(self.seconds_before_restart)

    async def switch_to_new_segment(self) -> None:
        self.segments.start_segment(datetime.now(UTC))
        if self._download:
            await _cancel_and_wait(self._download)

    def _newest_or_first_segment(self) -> Segment[ChatMessage]:
        now = datetime.now(UTC)
        existing = self.segments.before(now)
        return existing[-1] if existing else self.segments.start_segment(now)

    async def _download_into(self, segment: Segment[ChatMessage]) -> int | None:
        self._download = asyncio.create_task(chat_downloader.download_chat(self.channel_url, segment.file))
        try:
            await asyncio.wait([self._download])
        finally:
            await _cancel_and_wait(self._download)
        return None if self._download.cancelled() else self._download.result()
