import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from wyndis_ai.client.twitch import Stream, Twitch
from wyndis_ai.core.community import Channel
from wyndis_ai.streams.community import CommunityStreams
from wyndis_ai.streams.watch import StreamWatch

_ALICE = Channel("alice", "https://www.twitch.tv/alice_tv")
_BOB = Channel("bob", "https://www.twitch.tv/bob_tv")
_MATCH = Stream("road to level 10", "Counter-Strike", datetime(2026, 12, 19, 19, 2, tzinfo=UTC))


class CommunityStreamsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.live: dict[str, Stream] = {}
        twitch = cast(Twitch, SimpleNamespace(live_stream=AsyncMock(side_effect=self.live.get)))
        self.of_alice, self.of_bob = StreamWatch(_ALICE, twitch), StreamWatch(_BOB, twitch)
        self.streams = CommunityStreams([self.of_alice, self.of_bob])

    def assert_is(self, any_live: bool, all_offline: bool) -> None:
        self.assertEqual((self.streams.any_live(), self.streams.all_offline()), (any_live, all_offline))

    async def test_is_all_offline_only_once_twitch_has_said_so_of_every_channel(self) -> None:
        self.assert_is(any_live=False, all_offline=False)
        await self.of_alice.check()
        self.assert_is(any_live=False, all_offline=False)
        await self.of_bob.check()
        self.assert_is(any_live=False, all_offline=True)

    async def test_one_live_channel_makes_any_live_and_not_all_offline(self) -> None:
        self.live["bob_tv"] = _MATCH
        await self.of_alice.check()
        await self.of_bob.check()
        self.assert_is(any_live=True, all_offline=False)

    async def test_tells_the_channels_apart(self) -> None:
        self.live["bob_tv"] = _MATCH
        await self.of_alice.check()
        self.assertEqual(self.streams.states(), {"alice": "offline", "bob": "unknown"})
        await self.of_bob.check()
        self.assertEqual(self.streams.states(), {"alice": "offline", "bob": _MATCH})
        self.assertEqual(self.streams.offline_since(_ALICE), self.of_alice.offline_since)
        self.assertIsNotNone(self.streams.offline_since(_ALICE))
        self.assertIsNone(self.streams.offline_since(_BOB))
