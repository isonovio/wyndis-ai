import asyncio
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

from wyndis_ai.client.twitch import Stream, Twitch, TwitchError
from wyndis_ai.core.community import Channel
from wyndis_ai.streams.watch import StreamWatch

_LOGGER = "wyndis_ai.streams.watch"
_ALICE = Channel("alice", "https://www.twitch.tv/alice_tv")
_STARTED_AT = datetime(2026, 12, 19, 19, 2, tzinfo=UTC)
_MATCH = Stream("road to level 10", "Counter-Strike", _STARTED_AT)
_CHAT = Stream("winding down", "Just Chatting", _STARTED_AT)


class StreamWatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.live_stream = AsyncMock()
        self.watch = StreamWatch(_ALICE, cast(Twitch, SimpleNamespace(live_stream=self.live_stream)))

    async def check(self, *answers: Stream | TwitchError | None) -> None:
        self.live_stream.side_effect = answers
        for _ in answers:
            await self.watch.check()

    def assert_is(self, live: bool, offline: bool) -> None:
        self.assertEqual((self.watch.is_live, self.watch.offline_since is not None), (live, offline))

    async def test_before_the_first_answer_the_state_is_unknown_and_neither_live_nor_offline(self) -> None:
        self.assert_is(live=False, offline=False)
        with self.assertLogs(_LOGGER, "WARNING"):
            await self.check(TwitchError("503: try later"))
        self.assertEqual(self.watch.state, "unknown")
        self.assert_is(live=False, offline=False)

    async def test_holds_the_latest_answer(self) -> None:
        await self.check(_MATCH)
        self.assert_is(live=True, offline=False)
        await self.check(_CHAT)
        self.assertEqual(self.watch.state, _CHAT)
        await self.check(None)
        self.assertEqual(self.watch.state, "offline")
        self.assert_is(live=False, offline=True)
        self.live_stream.assert_awaited_with("alice_tv")

    async def test_a_failed_check_leaves_the_last_answer_in_place_with_a_warning(self) -> None:
        for answer in (_MATCH, None):
            await self.check(answer)
            with self.subTest(answer=answer), self.assertLogs(_LOGGER, "WARNING") as logs:
                await self.check(TwitchError("503: try later"))
            warning = "alice: could not check whether the channel is live: 503: try later"
            self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{warning}"])
            self.assert_is(live=answer is not None, offline=answer is None)

    async def test_is_offline_since_the_first_answer_that_said_so_and_anew_after_each_stream(self) -> None:
        before = datetime.now(UTC)
        await self.check(None)
        first = self.watch.offline_since
        await self.check(None)
        self.assertEqual(self.watch.offline_since, first)
        await self.check(_MATCH, None)
        assert first and self.watch.offline_since
        self.assertLess(before, first)
        self.assertLess(first, self.watch.offline_since)

    async def test_logs_only_the_first_answer_and_each_change_between_live_and_offline(self) -> None:
        with self.assertLogs(_LOGGER, "INFO") as logs:
            await self.check(None, None, _MATCH, _CHAT, None, None)
        self.assertEqual(logs.output, [f"INFO:{_LOGGER}:alice: {state}" for state in ("offline", "live", "offline")])

    async def test_asks_at_once_and_then_again_and_again(self) -> None:
        self.live_stream.return_value = None
        with patch(f"{_LOGGER}._SECONDS_BETWEEN_CHECKS", 0.001):
            watching = asyncio.create_task(self.watch.keep_watching())
            async with asyncio.timeout(10):
                while self.live_stream.await_count < 3:
                    await asyncio.sleep(0.001)
        watching.cancel()
        await asyncio.gather(watching, return_exceptions=True)
