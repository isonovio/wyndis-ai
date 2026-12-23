from dataclasses import dataclass, field
from typing import Self

import httpx2

from wyndis_ai.client.environment import read_environment_variables

_MOST_CHARACTERS = 2000
_WITHOUT_LINK_PREVIEWS = 1 << 2


class DiscordError(Exception):
    pass


@dataclass(frozen=True)
class DiscordWebhook:
    """Posts in the one channel that the address belongs to; anyone who has it can do so, so no error names it."""

    http: httpx2.AsyncClient
    url: str = field(repr=False)

    @classmethod
    def from_environment(cls, http: httpx2.AsyncClient) -> Self:
        (url,) = read_environment_variables("DISCORD_WEBHOOK_URL")
        return cls(http, url)

    async def post(self, text: str) -> None:
        message: dict[str, object] = {
            "content": text[:_MOST_CHARACTERS],
            "allowed_mentions": {"parse": []},
            "flags": _WITHOUT_LINK_PREVIEWS,
        }
        try:
            response = await self.http.post(self.url, json=message)
        except httpx2.HTTPError as error:
            raise DiscordError(repr(error)) from error
        if not response.is_success:
            raise DiscordError(f"refused with status {response.status_code}")
