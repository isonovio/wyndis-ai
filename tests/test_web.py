import unittest
from collections.abc import Callable

import httpx2

from wyndis_ai.client.web import Web, WebError

_URL = "https://archive.example/summary.txt"


def _page(content: bytes | str, content_type: str | None = "text/plain; charset=utf-8") -> httpx2.Response:
    return httpx2.Response(200, content=content, headers={"content-type": content_type} if content_type else {})


class WebTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.requests: list[httpx2.Request] = []

    async def fetch(self, respond: Callable[[httpx2.Request], httpx2.Response], url: str = _URL) -> str:
        def record_and_respond(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return respond(request)

        async with httpx2.AsyncClient(transport=httpx2.MockTransport(record_and_respond)) as http:
            return await Web(http).fetch_text(url)

    async def test_returns_the_text_of_the_page(self) -> None:
        text = await self.fetch(lambda request: _page("2026-12-19 News: café opened\n"))
        self.assertEqual(text, "2026-12-19 News: café opened\n")
        (request,) = self.requests
        self.assertEqual((request.method, str(request.url)), ("GET", _URL))

    async def test_any_text_type_but_a_web_page_is_taken(self) -> None:
        for content_type in ("text/plain", "text/markdown; charset=utf-8"):
            with self.subTest(content_type=content_type):
                self.assertEqual(await self.fetch(lambda request, kind=content_type: _page("notes", kind)), "notes")

    async def test_refuses_an_address_that_is_not_https_without_asking_for_it(self) -> None:
        for url in ("http://archive.example/summary.txt", "file:///etc/hosts", "archive.example/summary.txt"):
            with self.subTest(url=url), self.assertRaisesRegex(WebError, "not an https:// address"):
                await self.fetch(lambda request: _page("text"), url)
        self.assertEqual(self.requests, [])

    async def test_an_error_status_is_raised_as_one_line_that_names_the_address(self) -> None:
        with self.assertRaises(WebError) as raised:
            await self.fetch(lambda request: httpx2.Response(404, text="gone"))
        message = str(raised.exception)
        self.assertTrue(message.startswith(f"{_URL}: ") and "404" in message, message)
        self.assertNotIn("\n", message)

    async def test_a_redirect_is_not_followed(self) -> None:
        with self.assertRaisesRegex(WebError, "301"):
            await self.fetch(lambda request: httpx2.Response(301, headers={"location": "https://evil.example/"}))
        self.assertEqual(len(self.requests), 1)

    async def test_refuses_a_web_page_and_a_page_without_a_text_type(self) -> None:
        for content_type in ("text/html; charset=utf-8", "application/json", None):
            with self.subTest(content_type=content_type), self.assertRaisesRegex(WebError, "expected plain text"):
                await self.fetch(lambda request, kind=content_type: _page("<html></html>", kind))

    async def test_refuses_a_page_that_is_too_long(self) -> None:
        with self.assertRaisesRegex(WebError, "longer than 500,000 bytes"):
            await self.fetch(lambda request: _page(b"x" * 500_001))
        self.assertEqual(len(await self.fetch(lambda request: _page(b"x" * 500_000))), 500_000)

    async def test_refuses_text_that_is_not_utf8_and_text_that_is_blank(self) -> None:
        with self.assertRaisesRegex(WebError, "not UTF-8 text"):
            await self.fetch(lambda request: _page(b"\xff\xfe\x00"))
        with self.assertRaisesRegex(WebError, "empty"):
            await self.fetch(lambda request: _page(" \n"))

    async def test_a_failed_connection_is_raised_and_one_without_a_message_is_named_by_its_kind(self) -> None:
        def refuse(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ConnectError("connection refused", request=request)

        def time_out(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout("", request=request)

        with self.assertRaisesRegex(WebError, f"{_URL}: connection refused"):
            await self.fetch(refuse)
        with self.assertRaisesRegex(WebError, f"{_URL}: ReadTimeout"):
            await self.fetch(time_out)
