from dataclasses import dataclass

import httpx2

_RESPONSE_URL_PREFIX = "https://api.nightbot.tv/1/channel/send/"


class NightbotError(Exception):
    pass


@dataclass(frozen=True)
class Nightbot:
    """A response URL lets anyone who has it post in the chat, so no error names it."""

    http: httpx2.AsyncClient

    async def post_chat_message(self, response_url: str, message: str) -> None:
        if not response_url.startswith(_RESPONSE_URL_PREFIX):
            raise NightbotError("not a Nightbot response URL")
        try:
            response = await self.http.post(response_url, data={"message": message})
        except httpx2.HTTPError as error:
            raise NightbotError(repr(error)) from error
        if not response.is_success:
            raise NightbotError(f"refused with status {response.status_code}")
