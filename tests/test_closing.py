import unittest
from datetime import datetime, timedelta

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.journal.closing import AfterStreamClosingRule


class AfterStreamClosingRuleTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.offline_since: datetime | None = minute_after_start(8)
        self.community_is_offline = True
        self.rule = AfterStreamClosingRule(
            timedelta(minutes=5), lambda: self.offline_since, lambda: self.community_is_offline
        )
        self.entries = [chat_message_at(1, "gl today"), chat_message_at(10, "13-9 gg")]

    async def allows_closing(self, minutes_after_the_last_entry: int) -> bool:
        return await self.rule.allows_closing(self.entries, minute_after_start(10 + minutes_after_the_last_entry))

    async def test_allows_closing_what_began_before_the_channel_went_offline_once_it_is_quiet(self) -> None:
        self.assertTrue(await self.allows_closing(minutes_after_the_last_entry=5))

    async def test_does_not_allow_closing_before_the_quiet_period_is_over(self) -> None:
        self.assertFalse(await self.allows_closing(minutes_after_the_last_entry=4))

    async def test_does_not_allow_closing_unless_the_channel_is_offline(self) -> None:
        self.offline_since = None
        self.assertFalse(await self.allows_closing(minutes_after_the_last_entry=5))

    async def test_does_not_allow_closing_while_another_channel_of_the_community_is_live(self) -> None:
        self.community_is_offline = False
        self.assertFalse(await self.allows_closing(minutes_after_the_last_entry=5))

    async def test_keeps_what_began_while_the_channel_was_offline_until_it_has_been_live_again(self) -> None:
        self.offline_since = minute_after_start(0)
        two_days = 2 * 24 * 60
        self.assertFalse(await self.allows_closing(minutes_after_the_last_entry=two_days))
        self.offline_since = minute_after_start(two_days)
        self.assertTrue(await self.allows_closing(minutes_after_the_last_entry=two_days))
