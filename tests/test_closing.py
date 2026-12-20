import unittest
from datetime import timedelta

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.chat.closing import ChatClosingRule


class ChatClosingRuleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.channel_is_live = False
        self.rule = ChatClosingRule(timedelta(minutes=5), lambda: self.channel_is_live)
        self.chat_messages = [chat_message_at(1, "gl today"), chat_message_at(10, "13-9 gg")]

    async def allows_closing(self, minutes_after_the_last_message: int) -> bool:
        now = minute_after_start(10 + minutes_after_the_last_message)
        return await self.rule.allows_closing(self.chat_messages, now)

    async def test_allows_closing_once_chat_has_been_quiet_and_the_channel_is_not_live(self) -> None:
        self.assertTrue(await self.allows_closing(minutes_after_the_last_message=5))

    async def test_does_not_allow_closing_while_the_channel_is_live(self) -> None:
        self.channel_is_live = True
        self.assertFalse(await self.allows_closing(minutes_after_the_last_message=5))

    async def test_does_not_allow_closing_while_chat_is_active(self) -> None:
        self.assertFalse(await self.allows_closing(minutes_after_the_last_message=4))
