import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import NoReturn

from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.digest import DigestComposer
from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.chat.segments import Segments
from wyndis_ai.client import streamlink
from wyndis_ai.client.claude import Claude, ClaudeError
from wyndis_ai.client.streamlink import StreamlinkError

_LOG = logging.getLogger(__name__)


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
        await self._digest_closed_segments_in_order()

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

    async def _digest_closed_segments_in_order(self) -> None:
        for segment in self.segments.closed_segments_awaiting_digest(datetime.now(UTC)):
            try:
                entry = await self._digest(segment.chat_messages(datetime.now(UTC)))
            except ClaudeError as error:
                _LOG.warning("%s: digest failed and will be retried: %s", segment.chat.name, error)
                return
            self.segments.record_digest_of(segment, entry)

    async def _digest(self, chat_messages: list[ChatMessage]) -> str:
        if not chat_messages:
            return ""
        response = await self.claude.send_message(
            system_blocks=self.digest_composer.system_blocks,
            cached_user_blocks=[],
            uncached_user_block=self.digest_composer.compose_request(chat_messages),
        )
        if response.stop_reason != "end_turn":
            _LOG.warning("%s: digest ended with %s", self.channel_url, response.stop_reason)
        return self.digest_composer.compose_digest(chat_messages, response.text)
