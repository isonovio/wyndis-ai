from dataclasses import dataclass, field
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Self

import httpx2
import msgspec

from wyndis_ai.client.environment import read_environment_variables

_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
_STREAMS_URL = "https://api.twitch.tv/helix/streams"


class TwitchError(Exception):
    pass


class Stream(msgspec.Struct, frozen=True, rename={"category": "game_name"}):
    title: str
    category: str
    started_at: Annotated[datetime, msgspec.Meta(tz=True)]


class _Streams(msgspec.Struct):
    data: list[Stream]


class _Token(msgspec.Struct):
    access_token: str


class _Refusal(msgspec.Struct):
    message: str = "no reason given"


def _decode[Reply](response: httpx2.Response, reply_type: type[Reply]) -> Reply:
    try:
        if not response.is_success:
            refusal = msgspec.json.decode(response.content, type=_Refusal)
            raise TwitchError(f"{response.status_code}: {refusal.message}")
        return msgspec.json.decode(response.content, type=reply_type)
    except msgspec.DecodeError as error:
        raise TwitchError(f"{response.status_code}: unreadable reply: {error}") from error


@dataclass
class Twitch:
    """Twitch's API as an app without a user, which can read what is public."""

    http: httpx2.AsyncClient
    client_id: str
    client_secret: str = field(repr=False)
    _access_token: str | None = field(default=None, init=False, repr=False)

    @classmethod
    def from_environment(cls, http: httpx2.AsyncClient) -> Self:
        client_id, client_secret = read_environment_variables("TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET")
        return cls(http, client_id, client_secret)

    async def live_stream(self, login: str) -> Stream | None:
        """The channel's stream, or `None` while it is offline."""
        response = await self._request_streams(login, self._access_token or await self._renew_access_token())
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            response = await self._request_streams(login, await self._renew_access_token())
        streams = _decode(response, _Streams).data
        return streams[0] if streams else None

    async def _request_streams(self, login: str, access_token: str) -> httpx2.Response:
        headers = {"Client-Id": self.client_id, "Authorization": f"Bearer {access_token}"}
        request = self.http.build_request("GET", _STREAMS_URL, params={"user_login": login}, headers=headers)
        return await self._send(request)

    async def _renew_access_token(self) -> str:
        credentials = {"client_id": self.client_id, "client_secret": self.client_secret}
        form = {**credentials, "grant_type": "client_credentials"}
        response = await self._send(self.http.build_request("POST", _TOKEN_URL, data=form))
        self._access_token = _decode(response, _Token).access_token
        return self._access_token

    async def _send(self, request: httpx2.Request) -> httpx2.Response:
        try:
            return await self.http.send(request)
        except httpx2.HTTPError as error:
            raise TwitchError(repr(error)) from error
