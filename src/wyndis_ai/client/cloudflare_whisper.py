import base64
from dataclasses import dataclass, field
from pathlib import Path
from typing import Self

import httpx2
import msgspec

from wyndis_ai.client.environment import read_environment_variables
from wyndis_ai.client.transcription import TranscriptionError, Utterance

_URL = "https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/openai/whisper-large-v3-turbo"
_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT = 60
_SAMPLE_OF_MIXED_ENGLISH_AND_DUTCH = (
    "Hey guys, hoe is het? Nou, dat was echt een mooie ronde. One more match, then I'm done. "
    "Wie heeft er nog geld? Nice try, maakt niet uit."
)
_DECODING_SETTINGS: dict[str, object] = {
    "task": "transcribe",
    "language": "en",
    "initial_prompt": _SAMPLE_OF_MIXED_ENGLISH_AND_DUTCH,
    "condition_on_previous_text": False,
    "vad_filter": True,
}


class _Segment(msgspec.Struct):
    start: float
    text: str


class _Result(msgspec.Struct):
    text: str = ""
    segments: list[_Segment] = []


class _Error(msgspec.Struct):
    message: str


class _Reply(msgspec.Struct):
    success: bool = False
    result: _Result | None = None
    errors: list[_Error] = []


def _result_of(response: httpx2.Response) -> _Result:
    try:
        reply = msgspec.json.decode(response.content, type=_Reply)
    except msgspec.DecodeError as error:
        raise TranscriptionError(f"{response.status_code}: unreadable reply: {error}") from error
    if not reply.success or reply.result is None:
        reasons = "; ".join(error.message for error in reply.errors) or "no reason given"
        raise TranscriptionError(f"{response.status_code}: {reasons}")
    return reply.result


@dataclass(frozen=True)
class CloudflareWhisper:
    http: httpx2.AsyncClient
    account_id: str
    api_token: str = field(repr=False)

    @classmethod
    def from_environment(cls, http: httpx2.AsyncClient) -> Self:
        account_id, api_token = read_environment_variables("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN")
        return cls(http, account_id, api_token)

    async def transcribe(self, audio_file: Path) -> list[Utterance]:
        audio = base64.b64encode(audio_file.read_bytes()).decode()
        result = _result_of(await self._post({"audio": audio, **_DECODING_SETTINGS}))
        segments = result.segments or [_Segment(0, result.text)]
        return [Utterance(segment.start, segment.text.strip()) for segment in segments if segment.text.strip()]

    async def _post(self, request: dict[str, object]) -> httpx2.Response:
        url = _URL.format(account_id=self.account_id)
        try:
            return await self.http.post(
                url,
                json=request,
                headers={"Authorization": f"Bearer {self.api_token}"},
                timeout=_SECONDS_TO_WAIT_FOR_A_TRANSCRIPT,
            )
        except httpx2.HTTPError as error:
            raise TranscriptionError(repr(error)) from error
