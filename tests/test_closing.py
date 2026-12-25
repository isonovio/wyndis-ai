import unittest
from datetime import timedelta
from types import SimpleNamespace
from typing import cast

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.core.community import Channel
from wyndis_ai.journal.closing import AfterStreamClosingRule
from wyndis_ai.streams.community import CommunityStreams
from wyndis_ai.streams.watch import StreamWatch

_ALICE = Channel("alice", "https://www.twitch.tv/alice_tv")
_BOB = Channel("bob", "https://www.twitch.tv/bob_tv")


class AfterStreamClosingRuleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.of_alice, self.of_bob = (
            StreamWatch(channel, cast(Twitch, SimpleNamespace())) for channel in (_ALICE, _BOB)
        )
        self.of_alice.offline_since = minute_after_start(8)
        self.of_bob.offline_since = minute_after_start(0)
        streams = CommunityStreams([self.of_alice, self.of_bob])
        self.rule = AfterStreamClosingRule(timedelta(minutes=5), _ALICE, streams)
        self.entries = [chat_message_at(1, "gl today"), chat_message_at(10, "13-9 gg")]

    def allows_closing(self, minutes_after_the_last_entry: int) -> bool:
        return self.rule.allows_closing(self.entries, minute_after_start(10 + minutes_after_the_last_entry))

    def test_allows_closing_what_began_before_the_channel_went_offline_once_it_is_quiet(self) -> None:
        self.assertTrue(self.allows_closing(minutes_after_the_last_entry=5))

    def test_does_not_allow_closing_before_the_quiet_period_is_over(self) -> None:
        self.assertFalse(self.allows_closing(minutes_after_the_last_entry=4))

    def test_does_not_allow_closing_unless_the_channel_is_offline(self) -> None:
        self.of_alice.offline_since = None
        self.assertFalse(self.allows_closing(minutes_after_the_last_entry=5))

    def test_does_not_allow_closing_while_another_channel_of_the_community_is_live(self) -> None:
        self.of_bob.offline_since = None
        self.assertFalse(self.allows_closing(minutes_after_the_last_entry=5))

    def test_keeps_what_began_while_the_channel_was_offline_until_it_has_been_live_again(self) -> None:
        self.of_alice.offline_since = minute_after_start(0)
        two_days = 2 * 24 * 60
        self.assertFalse(self.allows_closing(minutes_after_the_last_entry=two_days))
        self.of_alice.offline_since = minute_after_start(two_days)
        self.assertTrue(self.allows_closing(minutes_after_the_last_entry=two_days))
