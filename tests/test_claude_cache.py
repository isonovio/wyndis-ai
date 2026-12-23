import unittest
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from chat_samples import minute_after_start
from wyndis_ai.client.claude import Claude, ClaudeError
from wyndis_ai.client.claude_cache import CacheKeeper

_SYSTEM = ["SYSTEM"]
_FIRST = ["ARCHIVE", "CHAT 1"]
_SECOND = ["ARCHIVE", "CHAT 1", "CHAT 2"]


class CacheKeeperTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.wanted = True
        self.refresh_cache = AsyncMock()
        claude = cast(Claude, SimpleNamespace(refresh_cache=self.refresh_cache))
        self.keeper = CacheKeeper("alice", claude, lambda: self.wanted)

    async def minutes_of_refreshes(self, first: int, last: int) -> list[int]:
        """The minutes at which a check a minute sends a request."""
        minutes: list[int] = []
        for minute in range(first, last + 1):
            sent = self.refresh_cache.await_count
            await self.keeper.refresh_if_expiring(minute_after_start(minute))
            minutes += [minute] * (self.refresh_cache.await_count - sent)
        return minutes

    async def test_wanted_blocks_are_read_again_every_50_minutes(self) -> None:
        self.keeper.keep(_SYSTEM, _FIRST, minute_after_start(0))
        self.assertEqual(await self.minutes_of_refreshes(1, 160), [50, 100, 150])
        self.refresh_cache.assert_awaited_with(_SYSTEM, _FIRST)

    async def test_new_blocks_replace_the_old_ones_and_start_the_time_over(self) -> None:
        self.keeper.keep(_SYSTEM, _FIRST, minute_after_start(0))
        self.keeper.keep(_SYSTEM, _SECOND, minute_after_start(40))
        self.assertEqual(await self.minutes_of_refreshes(41, 95), [90])
        self.refresh_cache.assert_awaited_once_with(_SYSTEM, _SECOND)

    async def test_unwanted_blocks_are_left_alone_and_forgotten_after_an_hour(self) -> None:
        self.wanted = False
        self.keeper.keep(_SYSTEM, _FIRST, minute_after_start(0))
        self.assertEqual(await self.minutes_of_refreshes(1, 60), [])
        self.wanted = True
        self.assertEqual(await self.minutes_of_refreshes(61, 200), [])

    async def test_blocks_wanted_again_before_the_hour_is_over_are_caught_at_the_next_check(self) -> None:
        self.wanted = False
        self.keeper.keep(_SYSTEM, _FIRST, minute_after_start(0))
        self.assertEqual(await self.minutes_of_refreshes(1, 52), [])
        self.wanted = True
        self.assertEqual(await self.minutes_of_refreshes(53, 60), [53])

    async def test_a_failure_is_tried_again_at_each_check_until_the_hour_is_over(self) -> None:
        self.keeper.keep(_SYSTEM, _FIRST, minute_after_start(0))
        self.refresh_cache.side_effect = ClaudeError("overloaded")
        with self.assertLogs("wyndis_ai.client.claude_cache", "WARNING"):
            self.assertEqual(await self.minutes_of_refreshes(1, 70), list(range(50, 60)))

    async def test_blocks_kept_during_a_refresh_are_not_replaced_by_the_older_ones(self) -> None:
        self.keeper.keep(_SYSTEM, _FIRST, minute_after_start(0))

        def keep_meanwhile(*_: object) -> None:
            self.keeper.keep(_SYSTEM, _SECOND, minute_after_start(50))

        self.refresh_cache.side_effect = keep_meanwhile
        await self.keeper.refresh_if_expiring(minute_after_start(50))
        await self.keeper.refresh_if_expiring(minute_after_start(100))
        self.refresh_cache.assert_awaited_with(_SYSTEM, _SECOND)

    async def test_nothing_is_kept_without_cached_blocks(self) -> None:
        self.keeper.keep(_SYSTEM, [], minute_after_start(0))
        self.assertEqual(await self.minutes_of_refreshes(1, 60), [])
