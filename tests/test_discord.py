import json
import os
import unittest
from collections.abc import Callable
from unittest.mock import patch

import httpx2

from wyndis_ai.client.discord import DiscordError, DiscordWebhook

_URL = "https://discord.com/api/webhooks/1000001/TOKEN"

type _Respond = Callable[[httpx2.Request], httpx2.Response]


def _time_out(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout("", request=request)


class DiscordWebhookTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.requests: list[httpx2.Request] = []

    async def post(self, text: str, respond: _Respond = lambda request: httpx2.Response(204)) -> None:
        def record_and_respond(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return respond(request)

        async with httpx2.AsyncClient(transport=httpx2.MockTransport(record_and_respond)) as http:
            with patch.dict(os.environ, {"DISCORD_WEBHOOK_URL": _URL}, clear=True):
                webhook = DiscordWebhook.from_environment(http)
            await webhook.post(text)

    async def test_posts_the_text_to_the_webhook_without_mentions_or_link_previews(self) -> None:
        await self.post("@everyone https://www.twitch.tv/alice_tv: chat-downloader exited")
        (request,) = self.requests
        self.assertEqual((request.method, str(request.url)), ("POST", _URL))
        expected: dict[str, object] = {
            "content": "@everyone https://www.twitch.tv/alice_tv: chat-downloader exited",
            "allowed_mentions": {"parse": []},
            "flags": 4,
        }
        self.assertEqual(json.loads(request.content), expected)

    async def test_a_text_over_discord_s_limit_is_cut(self) -> None:
        await self.post("x" * 2001)
        self.assertEqual(json.loads(self.requests[0].content)["content"], "x" * 2000)

    async def test_a_failure_is_raised_without_naming_the_address(self) -> None:
        failures: list[tuple[_Respond, str]] = [
            (lambda request: httpx2.Response(404, json={"message": "Unknown Webhook"}), "refused with status 404"),
            (_time_out, "ReadTimeout('')"),
        ]
        for respond, reason in failures:
            with self.subTest(reason=reason), self.assertRaises(DiscordError) as raised:
                await self.post("hi", respond)
            self.assertEqual(str(raised.exception), reason)

    async def test_its_text_form_leaves_out_the_address(self) -> None:
        async with httpx2.AsyncClient() as http:
            self.assertNotIn("TOKEN", repr(DiscordWebhook(http, _URL)))
