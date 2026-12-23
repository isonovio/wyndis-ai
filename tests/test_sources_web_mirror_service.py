import asyncio
import os
import tempfile
import unittest
from pathlib import Path

import httpx2

from folders import folder_at
from wyndis_ai.client.web import Web
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.sources.web_mirror_service import WebMirrorService

_LOGGER = "wyndis_ai.sources.web_mirror_service"
_SUMMARY = "https://archive.example/summary.txt"
_RULES = "https://archive.example/rules.txt"


class WebMirrorServiceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "mirror"
        self.mirror = WebMirror(folder_at(self.root))
        self.texts_by_url = {_SUMMARY: "summary\n", _RULES: "rules\n"}
        self.http = httpx2.AsyncClient(transport=httpx2.MockTransport(self.respond))
        self.addAsyncCleanup(self.http.aclose)

    def respond(self, request: httpx2.Request) -> httpx2.Response:
        text = self.texts_by_url.get(str(request.url))
        if text is None:
            return httpx2.Response(404)
        return httpx2.Response(200, content=text.encode(), headers={"content-type": "text/plain; charset=utf-8"})

    def service(self, seconds_between_refreshes: float = 60) -> WebMirrorService:
        return WebMirrorService(Web(self.http), self.mirror, [_SUMMARY, _RULES], seconds_between_refreshes)

    async def test_refresh_mirrors_every_listed_page(self) -> None:
        with self.assertLogs(_LOGGER, "INFO") as logs:
            await self.service().refresh()
        self.assertEqual((self.mirror.read(_SUMMARY), self.mirror.read(_RULES)), ("summary", "rules"))
        self.assertEqual(len(logs.output), 2)

    async def test_a_failed_fetch_keeps_the_last_copy_and_the_other_pages_are_still_refreshed(self) -> None:
        await self.service().refresh()
        del self.texts_by_url[_SUMMARY]
        self.texts_by_url[_RULES] = "new rules\n"
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            await self.service().refresh()
        self.assertEqual((self.mirror.read(_SUMMARY), self.mirror.read(_RULES)), ("summary", "new rules"))
        (warning,) = logs.output
        self.assertIn(f"not fetched: {_SUMMARY}: ", warning)

    async def test_a_page_that_has_not_changed_is_not_written_again(self) -> None:
        await self.service().refresh()
        for file in self.root.iterdir():
            os.utime(file, (1, 1))
        with self.assertNoLogs(_LOGGER, "INFO"):
            await self.service().refresh()
        self.assertEqual({file.stat().st_mtime for file in self.root.iterdir()}, {1})

    async def test_fetch_missing_fetches_only_the_pages_without_a_copy(self) -> None:
        self.mirror.save(_SUMMARY, "older summary")
        await self.service().fetch_missing()
        self.assertEqual((self.mirror.read(_SUMMARY), self.mirror.read(_RULES)), ("older summary", "rules"))

    async def test_keep_refreshing_starts_with_a_refresh(self) -> None:
        task = asyncio.create_task(self.service(seconds_between_refreshes=3600).keep_refreshing())
        async with asyncio.timeout(10):
            while self.mirror.read(_SUMMARY) != "summary":
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    async def test_keep_refreshing_refreshes_again_after_each_wait(self) -> None:
        task = asyncio.create_task(self.service(seconds_between_refreshes=0.01).keep_refreshing())
        async with asyncio.timeout(10):
            while self.mirror.read(_SUMMARY) != "summary":
                await asyncio.sleep(0.01)
            self.texts_by_url[_SUMMARY] = "a newer summary\n"
            while self.mirror.read(_SUMMARY) != "a newer summary":
                await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
