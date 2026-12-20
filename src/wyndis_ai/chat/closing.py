import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.client import streamlink
from wyndis_ai.client.streamlink import StreamlinkError

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatClosingRule:
    channel_url: str
    quiet_period: timedelta

    async def allows_closing(self, chat_messages: Sequence[ChatMessage], now: datetime) -> bool:
        if now - chat_messages[-1].at < self.quiet_period:
            return False
        return not await self._may_be_streaming()

    async def _may_be_streaming(self) -> bool:
        try:
            return await streamlink.is_streaming(self.channel_url)
        except StreamlinkError as error:
            _LOG.warning("%s: streaming status unknown: %s", self.channel_url, error)
            return True
