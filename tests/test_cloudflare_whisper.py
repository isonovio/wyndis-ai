import base64
import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import httpx2
import msgspec

from wyndis_ai.client.cloudflare_whisper import CloudflareWhisper
from wyndis_ai.client.transcription import Transcriber, TranscriptionError, Utterance

_URL = "https://api.cloudflare.com/client/v4/accounts/test-account/ai/run/@cf/openai/whisper-large-v3-turbo"
_AUDIO = b"made-up audio bytes \x00\xff"

type _Respond = Callable[[httpx2.Request], httpx2.Response]


def _segment(start: float, text: str) -> dict[str, object]:
    quality = {"temperature": 0, "avg_logprob": -0.2, "compression_ratio": 1.3, "no_speech_prob": 0.01}
    return {"start": start, "end": start + 2, "text": text, **quality}


def _transcribed(**result: object) -> _Respond:
    reply: dict[str, object] = {"result": result, "success": True, "errors": [], "messages": []}
    return lambda request: httpx2.Response(200, json=reply)


def _refused(status: int, *reasons: str) -> _Respond:
    errors = [{"code": 10000, "message": reason} for reason in reasons]
    return lambda request: httpx2.Response(status, json={"result": None, "success": False, "errors": errors})


class CloudflareWhisperTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.audio_file = Path(temp.name) / "chunk.flac"
        self.audio_file.write_bytes(_AUDIO)
        self.requests: list[httpx2.Request] = []

    async def transcribe(self, respond: _Respond) -> list[Utterance]:
        def record_and_respond(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return respond(request)

        async with httpx2.AsyncClient(transport=httpx2.MockTransport(record_and_respond)) as http:
            transcriber: Transcriber = CloudflareWhisper(http, "test-account", "test-token")
            return await transcriber.transcribe(self.audio_file)

    async def test_posts_the_audio_in_base64_with_the_decoding_settings_to_the_account_s_model(self) -> None:
        await self.transcribe(_transcribed(text=""))
        (request,) = self.requests
        self.assertEqual((request.method, str(request.url)), ("POST", _URL))
        self.assertEqual(request.headers["authorization"], "Bearer test-token")
        sample = (
            "Hey guys, hoe is het? Nou, dat was echt een mooie ronde. One more match, then I'm done. "
            "Wie heeft er nog geld? Nice try, maakt niet uit."
        )
        expected = {
            "audio": base64.b64encode(_AUDIO).decode(),
            "task": "transcribe",
            "language": "en",
            "initial_prompt": sample,
            "condition_on_previous_text": False,
            "vad_filter": True,
        }
        self.assertEqual(msgspec.json.decode(request.content), expected)

    async def test_waits_longer_for_a_transcript_than_the_http_client_does_for_other_replies(self) -> None:
        await self.transcribe(_transcribed(text=""))
        self.assertEqual(self.requests[0].extensions["timeout"]["read"], 60)

    async def test_returns_an_utterance_per_segment_with_its_start_and_trimmed_text(self) -> None:
        segments = [_segment(0, " I can see your blue sky"), _segment(27.5, "  "), _segment(30.06, " Out of time ")]
        utterances = await self.transcribe(_transcribed(text="ignored", segments=segments))
        self.assertEqual(utterances, [Utterance(0, "I can see your blue sky"), Utterance(30.06, "Out of time")])

    async def test_a_reply_without_segments_gives_its_text_as_one_utterance_from_the_start(self) -> None:
        self.assertEqual(await self.transcribe(_transcribed(text=" hello there")), [Utterance(0, "hello there")])
        self.assertEqual(await self.transcribe(_transcribed(text="", segments=[])), [])

    async def test_an_error_status_is_raised_with_every_reason_the_service_gives(self) -> None:
        with self.assertRaisesRegex(TranscriptionError, "^401: Authentication error; Token expired$"):
            await self.transcribe(_refused(401, "Authentication error", "Token expired"))

    async def test_a_reply_that_reports_failure_is_raised_whatever_its_status(self) -> None:
        with self.assertRaisesRegex(TranscriptionError, "^200: no reason given$"):
            await self.transcribe(_refused(200))
        without_result: dict[str, object] = {"success": True, "errors": []}
        with self.assertRaisesRegex(TranscriptionError, "^200: no reason given$"):
            await self.transcribe(lambda request: httpx2.Response(200, json=without_result))

    async def test_an_unreadable_reply_is_raised(self) -> None:
        with self.assertRaisesRegex(TranscriptionError, "^502: unreadable reply"):
            await self.transcribe(lambda request: httpx2.Response(502, text="<html>Bad gateway</html>"))

    async def test_a_failed_request_is_raised_on_one_line(self) -> None:
        def fail(request: httpx2.Request) -> httpx2.Response:
            raise httpx2.ReadTimeout("timed out\nafter 10 s", request=request)

        with self.assertRaisesRegex(TranscriptionError, "ReadTimeout") as raised:
            await self.transcribe(fail)
        self.assertNotIn("\n", str(raised.exception))

    async def test_a_missing_audio_file_is_not_a_transcription_error(self) -> None:
        self.audio_file.unlink()
        with self.assertRaises(FileNotFoundError):
            await self.transcribe(_transcribed(text=""))
        self.assertEqual(self.requests, [])


class FromEnvironmentTests(unittest.IsolatedAsyncioTestCase):
    async def test_reads_the_account_and_the_token_and_keeps_the_token_out_of_its_text_form(self) -> None:
        environment = {"CLOUDFLARE_ACCOUNT_ID": "test-account", "CLOUDFLARE_API_TOKEN": "test-token"}
        async with httpx2.AsyncClient() as http:
            with patch.dict(os.environ, environment, clear=True):
                client = CloudflareWhisper.from_environment(http)
        self.assertEqual((client.account_id, client.api_token), ("test-account", "test-token"))
        self.assertNotIn("test-token", repr(client))

    async def test_names_the_variables_that_are_missing(self) -> None:
        message = "missing environment variables: CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN"
        async with httpx2.AsyncClient() as http:
            with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ValueError, message):
                CloudflareWhisper.from_environment(http)
