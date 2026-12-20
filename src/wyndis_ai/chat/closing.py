from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from wyndis_ai.chat.messages import ChatMessage


@dataclass(frozen=True)
class ChatClosingRule:
    quiet_period: timedelta
    channel_is_live: Callable[[], bool]

    async def allows_closing(self, chat_messages: Sequence[ChatMessage], now: datetime) -> bool:
        return now - chat_messages[-1].at >= self.quiet_period and not self.channel_is_live()
