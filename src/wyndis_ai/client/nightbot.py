from dataclasses import dataclass

import httpx2

_RESPONSE_URL_PREFIX = "https://api.nightbot.tv/1/channel/send/"


class NightbotError(Exception):
    pass


@dataclass(frozen=True)
class Nightbot:
    http: httpx2.AsyncClient

    async def post_chat_message(self, response_url: str, message: str) -> None:
        if not response_url.startswith(_RESPONSE_URL_PREFIX):
            raise NightbotError(f"not a Nightbot response URL: {response_url}")
        try:
            response = await self.http.post(response_url, data={"message": message})
            response.raise_for_status()
        except httpx2.HTTPError as error:
            raise NightbotError(str(error)) from error
