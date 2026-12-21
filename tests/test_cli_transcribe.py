import os
import unittest
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

import httpx2
from typer.testing import CliRunner, Result

from wyndis_ai.cli.app import app
from wyndis_ai.client.transcription import Transcriber, TranscriptionError, Utterance


def _transcriber_with(transcribe: AsyncMock) -> Callable[[httpx2.AsyncClient], Transcriber]:
    return lambda http: cast(Transcriber, SimpleNamespace(transcribe=transcribe))


class TranscribeTests(unittest.TestCase):
    def transcribe(self, transcribe: AsyncMock) -> Result:
        with patch(
            "wyndis_ai.client.cloudflare_whisper.CloudflareWhisper.from_environment", _transcriber_with(transcribe)
        ):
            return CliRunner().invoke(app, ["transcribe", "chunk.flac"])

    def test_prints_each_utterance_after_its_start_in_seconds(self) -> None:
        transcribe = AsyncMock(return_value=[Utterance(0, "I can see your blue sky"), Utterance(27.5, "Out of time")])
        result = self.transcribe(transcribe)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(result.output, "   0.00 I can see your blue sky\n  27.50 Out of time\n")
        transcribe.assert_awaited_once_with(Path("chunk.flac"))

    def test_says_so_when_the_audio_holds_no_speech(self) -> None:
        result = self.transcribe(AsyncMock(return_value=[]))
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(result.output, "wyndis-ai: no speech found\n")

    def test_a_failed_request_or_an_unreadable_file_fails_with_a_message(self) -> None:
        failures = [TranscriptionError("401: Authentication error"), FileNotFoundError("chunk.flac is missing")]
        for failure in failures:
            with self.subTest(failure=failure):
                result = self.transcribe(AsyncMock(side_effect=failure))
                self.assertEqual(result.exit_code, 1)
                self.assertEqual(result.output, f"wyndis-ai: {failure}\n")

    def test_without_the_provider_s_environment_variables_it_fails_with_a_message(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            result = CliRunner().invoke(app, ["transcribe", "chunk.flac"])
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: missing environment variables: ", result.output)
        self.assertNotIn("Traceback", result.output)
