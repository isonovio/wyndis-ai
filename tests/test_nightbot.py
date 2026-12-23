import unittest
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx2

from wyndis_ai.client.nightbot import Nightbot, NightbotError

_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"


class NightbotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.requests: list[httpx2.Request] = []

    async def post(self, response_url: str, respond: Callable[[httpx2.Request], httpx2.Response]) -> None:
        def record_and_respond(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return respond(request)

        async with httpx2.AsyncClient(transport=httpx2.MockTransport(record_and_respond)) as http:
            await Nightbot(http).post_chat_message(response_url, "They're on Mirage & winning.")

    async def test_posts_the_message_as_a_form_field_to_the_response_url(self) -> None:
        await self.post(_RESPONSE_URL, lambda request: httpx2.Response(200, json={"status": 200}))
        (request,) = self.requests
        self.assertEqual((request.method, str(request.url)), ("POST", _RESPONSE_URL))
        self.assertEqual(parse_qs(request.content.decode()), {"message": ["They're on Mirage & winning."]})

    async def test_refuses_a_url_that_is_not_a_nightbot_response_url(self) -> None:
        for url in (
            "https://evil.example/1/channel/send/TOKEN",
            "https://api.nightbot.tv.evil.example/1/channel/send/T",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(NightbotError, "not a Nightbot response URL"):
                await self.post(url, lambda request: httpx2.Response(200))
        self.assertEqual(self.requests, [])

    async def test_an_error_status_is_raised(self) -> None:
        with self.assertRaisesRegex(NightbotError, "429"):
            await self.post(_RESPONSE_URL, lambda request: httpx2.Response(429, json={"status": 429}))

    async def test_no_error_names_the_response_url(self) -> None:
        def time_out(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout("", request=request)

        refusals: list[tuple[str, Callable[[httpx2.Request], httpx2.Response], str]] = [
            (_RESPONSE_URL, lambda request: httpx2.Response(404), "refused with status 404"),
            (_RESPONSE_URL, time_out, "ReadTimeout('')"),
            ("https://evil.example/TOKEN", lambda request: httpx2.Response(200), "not a Nightbot response URL"),
        ]
        for response_url, respond, reason in refusals:
            with self.subTest(reason=reason), self.assertRaises(NightbotError) as raised:
                await self.post(response_url, respond)
            self.assertEqual(str(raised.exception), reason)

    async def test_a_failed_connection_is_raised(self) -> None:
        def fail(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ConnectError("connection refused", request=request)

        with self.assertRaisesRegex(NightbotError, "connection refused"):
            await self.post(_RESPONSE_URL, fail)
