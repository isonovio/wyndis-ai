import asyncio
import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import httpx2

from listening import is_listening, unused_port, wait_until_listening
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.core.channel import Channel
from wyndis_ai.server import create_app, keep_serving

_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"


def _question(**changes: Any) -> dict[str, Any]:
    asked = {"twitch_channel": "bob_tv", "asker": "Viewer9", "question": "what map?", "response_url": _RESPONSE_URL}
    return {**asked, **changes}


class AskTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        channels = [
            Channel("alice", "https://www.twitch.tv/alice_tv", ["alice.md"]),
            Channel("bob", "https://www.twitch.tv/Bob_TV", ["bob.md"]),
        ]
        self.answer = AsyncMock()
        answer_service = cast(AnswerService, SimpleNamespace(answer=self.answer))
        self.app = create_app(channels, answer_service)

    async def request(self, method: str, **content: Any) -> httpx2.Response:
        transport = httpx2.ASGITransport(app=self.app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://wyndis-ai") as http:
            return await http.request(method, "/ask", **content)

    async def test_accepts_a_question_and_answers_it_for_the_channel_with_that_twitch_login(self) -> None:
        response = await self.request("POST", json=_question())
        self.assertEqual((response.status_code, response.content), (202, b""))
        self.answer.assert_awaited_once_with("bob", "Viewer9", "what map?", _RESPONSE_URL)

    async def test_the_twitch_login_matches_whatever_the_case(self) -> None:
        response = await self.request("POST", json=_question(twitch_channel="ALICE_tv"))
        self.assertEqual(response.status_code, 202)
        self.answer.assert_awaited_once_with("alice", "Viewer9", "what map?", _RESPONSE_URL)

    async def test_an_unknown_twitch_channel_is_not_found(self) -> None:
        response = await self.request("POST", json=_question(twitch_channel="carol_tv"))
        self.assertEqual((response.status_code, response.text), (404, "Unknown Twitch channel: carol_tv"))
        self.answer.assert_not_awaited()

    async def test_a_body_that_is_not_a_question_is_a_bad_request(self) -> None:
        missing_asker = {key: value for key, value in _question().items() if key != "asker"}
        bodies: list[dict[str, Any]] = [
            {"content": b"not json"},
            {"json": missing_asker},
            {"json": _question(question="a" * 501)},
            {"json": _question(question=7)},
        ]
        for body in bodies:
            with self.subTest(body=body):
                response = await self.request("POST", **body)
                self.assertEqual(response.status_code, 400)
        self.answer.assert_not_awaited()

    async def test_the_longest_twitch_message_is_accepted(self) -> None:
        response = await self.request("POST", json=_question(question="a" * 500))
        self.assertEqual(response.status_code, 202)

    async def test_only_post_is_allowed(self) -> None:
        response = await self.request("GET")
        self.assertEqual(response.status_code, 405)


class KeepServingTests(unittest.IsolatedAsyncioTestCase):
    async def test_serves_until_cancelled_and_then_finishes_the_answer_in_progress(self) -> None:
        answered: list[str] = []

        async def answer_slowly(channel_name: str, asker: str, question: str, response_url: str) -> None:
            await asyncio.sleep(0.2)
            answered.append(question)

        channels = [Channel("bob", "https://www.twitch.tv/bob_tv", ["bob.md"])]
        app = create_app(channels, cast(AnswerService, SimpleNamespace(answer=answer_slowly)))
        port = unused_port()
        serving = asyncio.create_task(keep_serving(app, port))
        await wait_until_listening(port)
        async with httpx2.AsyncClient() as http:
            response = await http.post(f"http://[::1]:{port}/ask", json=_question())
        self.assertEqual((response.status_code, answered), (202, []))
        serving.cancel()
        async with asyncio.timeout(10):
            await asyncio.gather(serving, return_exceptions=True)
        self.assertTrue(serving.cancelled())
        self.assertEqual(answered, ["what map?"])
        self.assertFalse(await is_listening(port))
