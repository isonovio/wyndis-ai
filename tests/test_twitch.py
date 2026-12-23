import os
import unittest
from collections.abc import Callable
from datetime import UTC, datetime
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx2

from wyndis_ai.client.twitch import Stream, Twitch, TwitchError

type _Respond = Callable[[httpx2.Request], httpx2.Response]

_LIVE: dict[str, object] = {
    "id": "1000001",
    "user_login": "alice_tv",
    "game_id": "32399",
    "game_name": "Counter-Strike",
    "type": "live",
    "title": "road to level 10",
    "tags": None,
    "viewer_count": 41,
    "started_at": "2026-12-19T19:02:11Z",
}


def _streams(*streams: dict[str, object]) -> _Respond:
    return lambda request: httpx2.Response(200, json={"data": streams, "pagination": {}})


def _refused(status: int, message: str) -> _Respond:
    return lambda request: httpx2.Response(status, json={"status": status, "message": message})


def _fail_to_connect(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("connection refused", request=request)


class TwitchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tokens = 0
        self.respond_to_token_request: _Respond = self.new_token
        self.respond_to_streams_request: _Respond = _streams(_LIVE)
        self.requests: list[httpx2.Request] = []
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(self.respond))
        self.addAsyncCleanup(http.aclose)
        self.twitch = Twitch(http, "test-client", "test-secret")

    def respond(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.host == "id.twitch.tv":
            return self.respond_to_token_request(request)
        return self.respond_to_streams_request(request)

    def new_token(self, _: httpx2.Request) -> httpx2.Response:
        self.tokens += 1
        reply = {"access_token": f"token-{self.tokens}", "expires_in": 5011271, "token_type": "bearer"}
        return httpx2.Response(200, json=reply)

    async def test_a_live_channel_has_a_title_a_category_and_a_start(self) -> None:
        stream = await self.twitch.live_stream("alice_tv")
        started_at = datetime(2026, 12, 19, 19, 2, 11, tzinfo=UTC)
        self.assertEqual(stream, Stream("road to level 10", "Counter-Strike", started_at))

    async def test_an_offline_channel_has_no_stream(self) -> None:
        self.respond_to_streams_request = _streams()
        self.assertIsNone(await self.twitch.live_stream("alice_tv"))

    async def test_asks_for_a_token_with_the_credentials_and_for_the_channel_with_the_token(self) -> None:
        await self.twitch.live_stream("alice_tv")
        for_token, for_streams = self.requests
        self.assertEqual((for_token.method, str(for_token.url)), ("POST", "https://id.twitch.tv/oauth2/token"))
        expected = {
            "client_id": ["test-client"],
            "client_secret": ["test-secret"],
            "grant_type": ["client_credentials"],
        }
        self.assertEqual(parse_qs(for_token.content.decode()), expected)
        self.assertEqual(str(for_streams.url), "https://api.twitch.tv/helix/streams?user_login=alice_tv")
        self.assertEqual(for_streams.headers["client-id"], "test-client")
        self.assertEqual(for_streams.headers["authorization"], "Bearer token-1")

    async def test_the_token_is_used_again_until_twitch_refuses_it(self) -> None:
        for _ in range(3):
            await self.twitch.live_stream("alice_tv")
        self.assertEqual(self.tokens, 1)

        def refuse_the_first_token(request: httpx2.Request) -> httpx2.Response:
            expired = request.headers["authorization"] == "Bearer token-1"
            return (_refused(401, "Invalid OAuth token") if expired else _streams(_LIVE))(request)

        self.respond_to_streams_request = refuse_the_first_token
        self.assertIsNotNone(await self.twitch.live_stream("alice_tv"))
        self.assertEqual(self.tokens, 2)

    async def test_each_failure_is_raised_on_one_line_without_the_secret(self) -> None:
        failures: list[tuple[_Respond, _Respond, str]] = [
            (_refused(400, "invalid client"), _streams(), "400: invalid client"),
            (self.new_token, _refused(401, "Invalid OAuth token"), "401: Invalid OAuth token"),
            (self.new_token, _refused(503, "try later"), "503: try later"),
            (self.new_token, lambda request: httpx2.Response(502, text="<html>"), "502: unreadable reply: "),
            (self.new_token, lambda request: httpx2.Response(200, json={}), "200: unreadable reply: "),
            (_fail_to_connect, _streams(), "ConnectError('connection refused')"),
            (self.new_token, _fail_to_connect, "ConnectError('connection refused')"),
        ]
        for to_token_request, to_streams_request, reason in failures:
            self.respond_to_token_request, self.respond_to_streams_request = to_token_request, to_streams_request
            with self.subTest(reason=reason), self.assertRaises(TwitchError) as raised:
                await self.twitch.live_stream("alice_tv")
            message = str(raised.exception)
            self.assertTrue(message.startswith(reason), message)
            self.assertNotIn("\n", message)
            self.assertNotIn("test-secret", message)
            self.twitch = Twitch(self.twitch.http, "test-client", "test-secret")

    async def test_is_built_from_the_environment_and_keeps_the_secret_out_of_its_text_form(self) -> None:
        environment = {"TWITCH_CLIENT_ID": "test-client", "TWITCH_CLIENT_SECRET": "test-secret"}
        with patch.dict(os.environ, environment, clear=True):
            twitch = Twitch.from_environment(self.twitch.http)
        await twitch.live_stream("alice_tv")
        self.assertEqual((twitch.client_id, twitch.client_secret), ("test-client", "test-secret"))
        self.assertNotIn("test-secret", repr(twitch))
        self.assertNotIn("token-1", repr(twitch))
