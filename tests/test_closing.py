import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.chat.closing import ChatClosingRule
from wyndis_ai.client.streamlink import StreamlinkError

_URL = "https://www.twitch.tv/alice"
_LOGGER = "wyndis_ai.chat.closing"


class ChatClosingRuleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.is_streaming = AsyncMock(return_value=False)
        patcher = patch("wyndis_ai.chat.closing.streamlink.is_streaming", self.is_streaming)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.rule = ChatClosingRule(_URL, quiet_period=timedelta(minutes=5))
        self.chat_messages = [chat_message_at(1, "gl today"), chat_message_at(10, "13-9 gg")]

    async def allows_closing(self, minutes_after_the_last_message: int) -> bool:
        now = minute_after_start(10 + minutes_after_the_last_message)
        return await self.rule.allows_closing(self.chat_messages, now)

    async def test_allows_closing_once_chat_has_been_quiet_and_the_channel_is_not_streaming(self) -> None:
        self.assertTrue(await self.allows_closing(minutes_after_the_last_message=5))
        self.is_streaming.assert_awaited_once_with(_URL)

    async def test_does_not_allow_closing_while_the_channel_is_streaming(self) -> None:
        self.is_streaming.return_value = True
        self.assertFalse(await self.allows_closing(minutes_after_the_last_message=5))

    async def test_does_not_allow_closing_when_the_streaming_status_is_unknown(self) -> None:
        self.is_streaming.side_effect = StreamlinkError("Unable to open URL")
        with self.assertLogs(_LOGGER, "WARNING"):
            self.assertFalse(await self.allows_closing(minutes_after_the_last_message=5))

    async def test_does_not_allow_closing_while_chat_is_active_and_does_not_ask_streamlink(self) -> None:
        self.assertFalse(await self.allows_closing(minutes_after_the_last_message=4))
        self.is_streaming.assert_not_awaited()
