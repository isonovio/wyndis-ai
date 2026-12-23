import asyncio
import logging
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

from wyndis_ai.alerts.service import AlertService
from wyndis_ai.client.discord import DiscordError, DiscordWebhook

_LOGGER = "wyndis_ai.alerts.service"
_NOW = datetime(2026, 12, 19, 19, 0, tzinfo=UTC)
_HOUR = timedelta(hours=1)


class AlertServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.post = AsyncMock()
        self.service = AlertService(cast(DiscordWebhook, SimpleNamespace(post=self.post)), _HOUR)
        self.log = logging.Logger("wyndis_ai.chat.capture")
        self.log.addHandler(self.service)

    def warn(self, channel: str) -> None:
        self.log.warning("%s: chat-downloader exited", channel)

    async def posted_at(self, now: datetime) -> list[str]:
        self.post.reset_mock()
        await self.service.post_due(now)
        return [call.args[0] for call in self.post.await_args_list]

    async def test_posts_the_level_the_logger_and_the_first_line_of_a_warning_or_an_error(self) -> None:
        self.log.info("alice: live")
        self.warn("alice")
        self.log.error("nothing restored: %s", "bucket is gone\ndetails")
        expected = [
            "WARNING wyndis_ai.chat.capture alice: chat-downloader exited",
            "ERROR wyndis_ai.chat.capture nothing restored: bucket is gone",
        ]
        self.assertEqual(await self.posted_at(_NOW), expected)
        self.assertEqual(await self.posted_at(_NOW + _HOUR), [])

    async def test_what_repeats_is_posted_again_only_after_the_time_between_repeats_as_the_latest_line(self) -> None:
        self.warn("alice")
        await self.posted_at(_NOW)
        for channel in ("alice", "alice", "bob"):
            self.warn(channel)
        self.assertEqual(await self.posted_at(_NOW + _HOUR - timedelta(seconds=1)), [])
        expected = ["WARNING wyndis_ai.chat.capture bob: chat-downloader exited (3 times)"]
        self.assertEqual(await self.posted_at(_NOW + _HOUR), expected)

    async def test_what_could_not_be_posted_is_logged_and_posted_at_the_next_check(self) -> None:
        self.warn("alice")
        self.post.side_effect = DiscordError("refused with status 503")
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            await self.service.post_due(_NOW)
        reason = "alerts not posted yet and will be retried: refused with status 503"
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:{reason}"])
        self.post.side_effect = None
        expected = ["WARNING wyndis_ai.chat.capture alice: chat-downloader exited"]
        self.assertEqual(await self.posted_at(_NOW + timedelta(minutes=1)), expected)

    async def test_a_malformed_log_call_raises_nothing_and_is_not_posted(self) -> None:
        with patch.object(logging, "raiseExceptions", False):
            self.log.warning("%s: exited with %d", "alice", "no number")
        self.assertEqual(await self.posted_at(_NOW), [])

    async def test_while_listening_it_takes_what_any_logger_logs_and_at_the_end_posts_what_is_due(self) -> None:
        async with self.service.listening():
            logging.getLogger("a_library").warning("connection lost")
            self.post.assert_not_awaited()
        self.post.assert_awaited_once_with("WARNING a_library connection lost")
        self.assertNotIn(self.service, logging.root.handlers)

    async def test_the_error_that_ends_the_listening_is_posted_and_raised(self) -> None:
        with self.assertRaisesRegex(ValueError, "no bucket"):
            async with self.service.listening():
                raise ValueError("no bucket")
        self.post.assert_awaited_once_with("stopped by ValueError('no bucket')")
        self.assertNotIn(self.service, logging.root.handlers)

    async def test_keep_posting_says_first_that_the_service_started_and_checks_again_and_again(self) -> None:
        with patch(f"{_LOGGER}._SECONDS_BETWEEN_CHECKS", 0.001):
            posting = asyncio.create_task(self.service.keep_posting())
            async with asyncio.timeout(10):
                while self.post.await_count < 1:
                    await asyncio.sleep(0.001)
                self.log.error("nothing restored")
                while self.post.await_count < 2:
                    await asyncio.sleep(0.001)
        posting.cancel()
        await asyncio.gather(posting, return_exceptions=True)
        expected = ["started", "ERROR wyndis_ai.chat.capture nothing restored"]
        self.assertEqual([call.args[0] for call in self.post.await_args_list], expected)
