import unittest
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock

import httpx2
import msgspec

from chat_samples import VIEWER9
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.server.ask import ask_route
from wyndis_ai.server.http import create_app

_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"


def _question(**changes: Any) -> dict[str, Any]:
    asked = {
        "twitch_channel": "bob_tv",
        "asker": msgspec.to_builtins(VIEWER9),
        "question": "what map?",
        "response_url": _RESPONSE_URL,
    }
    return {**asked, **changes}


class AskTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.alice, self.bob, carol = (
            Channel(name, f"https://www.twitch.tv/{name}_TV") for name in ("alice", "bob", "carol")
        )
        friends, others = Community("friends", [self.alice, self.bob], ["f.md"]), Community("others", [carol], ["o.md"])
        self.answers = {community.name: AsyncMock() for community in (friends, others)}
        services = [
            cast(AnswerService, SimpleNamespace(community=community, answer=self.answers[community.name]))
            for community in (friends, others)
        ]
        self.app = create_app([ask_route(services)])

    def assert_nothing_is_answered(self) -> None:
        for answer in self.answers.values():
            answer.assert_not_awaited()

    async def request(self, method: str, **content: Any) -> httpx2.Response:
        transport = httpx2.ASGITransport(app=self.app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://wyndis-ai") as http:
            return await http.request(method, "/ask", **content)

    async def test_accepts_a_question_and_has_the_community_of_the_channel_with_that_twitch_login_answer_it(
        self,
    ) -> None:
        response = await self.request("POST", json=_question())
        self.assertEqual((response.status_code, response.content), (202, b""))
        self.answers["friends"].assert_awaited_once_with(self.bob, VIEWER9, "what map?", _RESPONSE_URL)
        self.answers["others"].assert_not_awaited()

    async def test_the_twitch_login_matches_whatever_the_case(self) -> None:
        response = await self.request("POST", json=_question(twitch_channel="ALICE_tv"))
        self.assertEqual(response.status_code, 202)
        self.answers["friends"].assert_awaited_once_with(self.alice, VIEWER9, "what map?", _RESPONSE_URL)

    async def test_an_unknown_twitch_channel_is_not_found(self) -> None:
        response = await self.request("POST", json=_question(twitch_channel="dave_tv"))
        self.assertEqual((response.status_code, response.text), (404, "Unknown Twitch channel: dave_tv"))
        self.assert_nothing_is_answered()

    async def test_a_body_that_is_not_a_question_is_a_bad_request(self) -> None:
        missing_asker = {key: value for key, value in _question().items() if key != "asker"}
        bodies: list[dict[str, Any]] = [
            {"content": b"not json"},
            {"json": missing_asker},
            {"json": _question(question="a" * 501)},
            {"json": _question(question=7)},
            {"json": _question(asker="Viewer9")},
        ]
        for body in bodies:
            with self.subTest(body=body):
                response = await self.request("POST", **body)
                self.assertEqual(response.status_code, 400)
        self.assert_nothing_is_answered()

    async def test_the_longest_twitch_message_is_accepted(self) -> None:
        response = await self.request("POST", json=_question(question="a" * 500))
        self.assertEqual(response.status_code, 202)

    async def test_only_post_is_allowed(self) -> None:
        response = await self.request("GET")
        self.assertEqual(response.status_code, 405)
