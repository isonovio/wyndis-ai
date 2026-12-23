import asyncio
import logging
from dataclasses import dataclass
from typing import NoReturn

from wyndis_ai.client.web import Web, WebError
from wyndis_ai.sources.web_mirror import WebMirror

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class WebMirrorService:
    web: Web
    mirror: WebMirror
    urls: list[str]
    seconds_between_refreshes: float

    async def refresh(self) -> None:
        for url in self.urls:
            await self._refresh(url)

    async def fetch_missing(self) -> None:
        for url in self.urls:
            if not self.mirror.read(url):
                await self._refresh(url)

    async def keep_refreshing(self) -> NoReturn:
        while True:
            await self.refresh()
            await asyncio.sleep(self.seconds_between_refreshes)

    async def _refresh(self, url: str) -> None:
        try:
            text = await self.web.fetch_text(url)
        except WebError as error:
            _LOG.warning("not fetched: %s", error)
            return
        if text.strip() != self.mirror.read(url):
            self.mirror.save(url, text)
            _LOG.info("%s: mirrored a new text", url)
