import unittest
from datetime import timedelta

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.journal.closing import QuietOfflineClosingRule


class QuietOfflineClosingRuleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.channel_is_offline = True
        self.rule = QuietOfflineClosingRule(timedelta(minutes=5), lambda: self.channel_is_offline)
        self.entries = [chat_message_at(1, "gl today"), chat_message_at(10, "13-9 gg")]

    async def allows_closing(self, minutes_after_the_last_entry: int) -> bool:
        return await self.rule.allows_closing(self.entries, minute_after_start(10 + minutes_after_the_last_entry))

    async def test_allows_closing_once_the_last_entry_is_old_enough_and_the_channel_is_offline(self) -> None:
        self.assertTrue(await self.allows_closing(minutes_after_the_last_entry=5))

    async def test_does_not_allow_closing_unless_the_channel_is_offline(self) -> None:
        self.channel_is_offline = False
        self.assertFalse(await self.allows_closing(minutes_after_the_last_entry=5))

    async def test_does_not_allow_closing_before_the_quiet_period_is_over(self) -> None:
        self.assertFalse(await self.allows_closing(minutes_after_the_last_entry=4))
