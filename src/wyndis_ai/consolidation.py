import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, NoReturn

import msgspec

from wyndis_ai.capture import ChatCapture
from wyndis_ai.client import streamlink
from wyndis_ai.client.claude import Claude, ClaudeError
from wyndis_ai.client.streamlink import StreamlinkError
from wyndis_ai.digest import DigestComposer
from wyndis_ai.records import ChatMessage
from wyndis_ai.segments import Segment, Segments

_LOG = logging.getLogger(__name__)
_Minutes = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class ConsolidationConfig:
    instructions_file: str
    minutes_between_checks: _Minutes = 60
    quiet_minutes: _Minutes = 5


@dataclass(frozen=True)
class ChatConsolidator:
    channel_url: str
    segments: Segments
    capture: ChatCapture
    claude: Claude
    digest_composer: DigestComposer
    seconds_between_checks: float
    quiet_period: timedelta

    async def keep_consolidating(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.seconds_between_checks)
            await self.consolidate_once()

    async def consolidate_once(self) -> None:
        if await self._newest_segment_can_be_closed():
            await self.capture.switch_to_new_segment()
        for segment in self.segments.closed_segments_without_digest(datetime.now(UTC)):
            await self._save_digest_of(segment)

    async def _newest_segment_can_be_closed(self) -> bool:
        now = datetime.now(UTC)
        newest = self.segments.before(now)[-1:]
        chat_messages = [message for segment in newest for message in segment.chat_messages(now)]
        if not chat_messages or now - chat_messages[-1].at < self.quiet_period:
            return False
        return not await self._may_be_streaming()

    async def _may_be_streaming(self) -> bool:
        try:
            return await streamlink.is_streaming(self.channel_url)
        except StreamlinkError as error:
            _LOG.warning("%s: streaming status unknown: %s", self.channel_url, error)
            return True

    async def _save_digest_of(self, segment: Segment) -> None:
        chat_messages = segment.chat_messages(datetime.now(UTC))
        try:
            segment.save_digest(await self._digest(chat_messages))
        except ClaudeError as error:
            _LOG.warning("%s: digest failed and will be retried: %s", segment.chat.name, error)

    async def _digest(self, chat_messages: list[ChatMessage]) -> str:
        if not chat_messages:
            return ""
        prompt = self.digest_composer.compose_prompt(chat_messages)
        response = await self.claude.send_message(
            system_blocks=prompt.system_blocks,
            cached_user_blocks=prompt.context_blocks,
            uncached_user_block=prompt.question_block,
        )
        if response.stop_reason != "end_turn":
            _LOG.warning("%s: digest ended with %s", self.channel_url, response.stop_reason)
        return self.digest_composer.compose_digest(chat_messages, response.text)
