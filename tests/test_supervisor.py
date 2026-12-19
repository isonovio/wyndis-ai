import asyncio
import os
import signal
import socket
import tempfile
import unittest
from collections.abc import Callable, Coroutine
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx2

from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.channel import Channel
from wyndis_ai.chat.config import ChatConfig
from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.config import Config
from wyndis_ai.server import ServerConfig
from wyndis_ai.supervisor import run_service

_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"


def _claude_without_credentials(config: ClaudeConfig) -> SimpleNamespace:
    return SimpleNamespace(config=config)


def _unused_port() -> int:
    with socket.socket(socket.AF_INET6) as listener:
        listener.bind(("::", 0))
        return listener.getsockname()[1]


class RunServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        for name in ("instructions.md", "digest.md", "alice.md", "bob.md"):
            (folder / name).write_text(name, "utf-8")
        channels = [
            Channel("alice", "https://www.twitch.tv/alice_tv", [str(folder / "alice.md")]),
            Channel("bob", "https://www.twitch.tv/bob_tv", [str(folder / "bob.md")]),
        ]
        chat, answer = ChatConfig(str(folder / "digest.md")), AnswerConfig(str(folder / "instructions.md"))
        self.config = Config(channels, chat, answer, str(folder / "data"), ServerConfig(_unused_port()))
        self.started: list[str] = []
        self.answer = AsyncMock()
        self.replace("wyndis_ai.supervisor.Claude.from_environment", _claude_without_credentials)
        self.replace("wyndis_ai.supervisor.ChatCapture.keep_downloading", self.run_forever_as("capture"))
        self.replace("wyndis_ai.supervisor.ChatConsolidator.keep_consolidating", self.run_forever_as("consolidation"))
        self.replace("wyndis_ai.supervisor.AnswerService.answer", self.answer)

    def replace(self, target: str, replacement: object) -> None:
        patcher = patch(target, replacement)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_forever_as(self, name: str) -> Callable[[object], Coroutine[None, None, None]]:
        async def run_forever(_: object) -> None:
            self.started.append(name)
            await asyncio.Event().wait()

        return run_forever

    async def start(self) -> asyncio.Task[None]:
        service = asyncio.create_task(run_service(self.config))
        async with asyncio.timeout(10):
            while not await self.is_listening():
                await asyncio.sleep(0.01)
        return service

    async def is_listening(self) -> bool:
        try:
            _, writer = await asyncio.open_connection("::1", self.config.server.port)
        except OSError:
            return False
        writer.close()
        await writer.wait_closed()
        return True

    async def test_runs_capture_and_consolidation_for_every_channel_and_answers_over_http(self) -> None:
        service = await self.start()
        question = {"twitch_channel": "bob_tv", "asker": "Viewer9", "question": "hi?", "response_url": _RESPONSE_URL}
        async with httpx2.AsyncClient() as http:
            response = await http.post(f"http://[::1]:{self.config.server.port}/ask", json=question)
        self.assertEqual(response.status_code, 202)
        self.answer.assert_awaited_once_with("bob", "Viewer9", "hi?", _RESPONSE_URL)
        self.assertEqual(sorted(self.started), ["capture", "capture", "consolidation", "consolidation"])
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    async def test_a_termination_signal_stops_everything_and_returns(self) -> None:
        service = await self.start()
        os.kill(os.getpid(), signal.SIGTERM)
        async with asyncio.timeout(10):
            await service
        self.assertFalse(await self.is_listening())
