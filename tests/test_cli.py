import json
import os
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

import httpx2
from typer.testing import CliRunner, Result

from chat_samples import chat_line, chat_message_at, minute_after_start
from folders import folder_at
from wyndis_ai.cli import app
from wyndis_ai.client.claude import ClaudeResponse
from wyndis_ai.client.transcription import Transcriber, TranscriptionError, Utterance
from wyndis_ai.journal.segments import Segments
from wyndis_ai.records.chat import ChatMessage
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.state.review import fingerprint_of
from wyndis_ai.state.web_mirror.store import WebMirror

_VIEWER_NOTES = "notes/alice/viewers/viewer_one-1001.md"
_TOPIC_NOTES = "notes/alice/topics/schedule.md"
_DIGEST = "speech/alice/digest.md"

_CONFIG = """
data_dir = "data"

[chat]
digest_instructions_file = "chat-digest.md"

[speech]
digest_instructions_file = "speech-digest.md"

[notes]
instructions_file = "notes.md"

[answer]
instructions_file = "instructions.md"

[[channels]]
name = "alice"
url = "https://www.twitch.tv/alice_tv"
knowledge_files = ["alice.md"]
timezone = "Europe/Amsterdam"
"""


class ReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.config = folder / "config.toml"
        self.config.write_text(_CONFIG, "utf-8")
        (folder / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (folder / "alice.md").write_text("KNOWLEDGE", "utf-8")
        lines = chat_line(chat_message_at(1, "early")) + chat_line(chat_message_at(30, "late"))
        segments = Segments(folder_at(folder / "data" / "chat" / "alice"), ChatMessage.parse)
        segments.start_segment(minute_after_start(0)).file.write_bytes(lines)

    def replay(self, *arguments: str, channel: str = "alice") -> Result:
        command = ["replay", "--config", str(self.config), "--channel", channel, *arguments, "what map is this?"]
        return CliRunner().invoke(app, command)

    def test_prints_every_block_of_the_prompt(self) -> None:
        result = self.replay("--at", "2026-12-19T20:10:00", "--asker", "Viewer9")
        self.assertEqual(result.exit_code, 0, result.output)
        expected = (
            "=== system 1/2\nINSTRUCTIONS\n"
            "=== system 2/2\nKNOWLEDGE\n"
            '=== context 1/1\n<chat_and_speech date="2026-12-19">\n20:01:00 Viewer1: early\n</chat_and_speech>\n'
            "=== question\nCurrent time: 2026-12-19 20:10:00 CET\n<question>\nViewer9: what map is this?\n</question>\n"
        )
        self.assertEqual(result.output, expected)

    def test_prints_the_channel_s_speech_digests_and_its_speech_among_the_chat(self) -> None:
        segments = Segments(folder_at(self.config.parent / "data" / "speech" / "alice"), SpeechEntry.parse)
        segments.record_digest_of(segments.start_segment(minute_after_start(-600)), "STREAM")
        said = [SpeechEntry(minute_after_start(minute), text) for minute, text in ((0, "Hello chat."), (2, "Nice."))]
        segments.start_segment(minute_after_start(0)).file.write_bytes(b"".join(entry.to_line() for entry in said))
        output = self.replay("--at", "2026-12-19T20:10").output
        lines = ["20:00 [speech] Hello chat.", "20:01:00 Viewer1: early", "20:02 [speech] Nice."]
        chat_and_speech = "\n".join(['<chat_and_speech date="2026-12-19">', *lines, "</chat_and_speech>"])
        speech_digests = "=== context 1/2\n<speech_digests>\nSTREAM\n</speech_digests>\n"
        self.assertIn(f"{speech_digests}=== context 2/2\n{chat_and_speech}\n", output)

    def test_prints_the_notes_as_a_context_block_before_the_chat(self) -> None:
        notes = self.config.parent / "data" / "notes" / "alice" / "topics"
        notes.mkdir(parents=True)
        (notes / "running-jokes.md").write_text("2026-12-19 20:00 gg after every round\n", "utf-8")
        output = self.replay("--at", "2026-12-19T20:10").output
        statements = "topic running-jokes\n2026-12-19 20:00 gg after every round"
        notes_block = f"=== context 1/2\n<community_notes>\n{statements}\n</community_notes>\n"
        self.assertIn(f"{notes_block}=== context 2/2\n<chat_and_speech", output)

    def test_prints_the_mirrored_copy_of_a_reference_page_as_the_first_context_block(self) -> None:
        url = "https://archive.example/summary.txt"
        self.config.write_text(_CONFIG + f'reference_files = ["{url}"]\n', "utf-8")
        self.assertIn("=== context 1/1\n<chat_and_speech", self.replay("--at", "2026-12-19T20:10").output)
        WebMirror(folder_at(self.config.parent / "data" / "web-mirror")).save(url, "2026-12-19 Alpha 2-1 Beta\n")
        output = self.replay("--at", "2026-12-19T20:10").output
        reference = f'=== context 1/2\n<reference source="{url}">\n2026-12-19 Alpha 2-1 Beta\n</reference>\n'
        self.assertIn(f"{reference}=== context 2/2\n<chat_and_speech", output)

    def test_a_moment_with_an_offset_is_taken_as_given(self) -> None:
        result = self.replay("--at", "2026-12-19T19:10:00+00:00")
        self.assertIn("Current time: 2026-12-19 20:10:00 CET", result.output)

    def test_without_a_moment_it_uses_the_current_time(self) -> None:
        result = self.replay()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Viewer1: late", result.output)

    def test_an_unknown_channel_fails_with_a_message(self) -> None:
        result = self.replay(channel="bob")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: Unknown channel: bob", result.output)

    def send(self) -> Result:
        with patch.dict("os.environ", {"HOME": str(self.config.parent)}, clear=True):
            return self.replay("--send")

    def test_send_passes_the_prompt_to_claude_and_prints_the_answer_and_token_usage(self) -> None:
        response = ClaudeResponse("They are on Mirage.", "claude-opus-5-5", "end_turn", 40, 900, 0, 25)
        with patch("wyndis_ai.cli.Claude.send_message", AsyncMock(return_value=response)) as send_message:
            result = self.send()
        self.assertEqual(result.exit_code, 0, result.output)
        expected = (
            "=== answer\nThey are on Mirage.\n"
            "=== usage\nmodel=claude-opus-5-5 stop_reason=end_turn "
            "uncached_input=40 cache_read=900 cache_write=0 output=25\n"
        )
        self.assertTrue(result.output.endswith(expected), result.output)
        assert send_message.await_args
        sent = send_message.await_args.kwargs
        self.assertEqual(sent["system_blocks"], ["INSTRUCTIONS", "KNOWLEDGE"])
        self.assertEqual(len(sent["cached_user_blocks"]), 1)
        self.assertIn("<question>", sent["uncached_user_block"])

    def test_send_without_credentials_fails_with_a_message(self) -> None:
        result = self.send()
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: ", result.output)
        self.assertNotIn("Traceback", result.output)


class RunTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name) / "config.toml"
        self.config.write_text(_CONFIG + "[backup]\n", "utf-8")
        for name in ("instructions.md", "chat-digest.md", "speech-digest.md", "notes.md", "alice.md"):
            (self.config.parent / name).write_text(name, "utf-8")

    def run_with(self, environment: dict[str, str]) -> Result:
        with (
            patch("wyndis_ai.cli.logging.basicConfig"),
            patch("wyndis_ai.supervisor.Claude.from_environment"),
            patch.dict(os.environ, environment, clear=True),
        ):
            return CliRunner().invoke(app, ["run", "--config", str(self.config)])

    def test_without_the_transcription_provider_s_environment_variables_it_fails_with_a_message(self) -> None:
        result = self.run_with({})
        self.assertEqual(result.exit_code, 1)
        missing = "CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN"
        self.assertEqual(result.output, f"wyndis-ai: missing environment variables: {missing}\n")

    def test_a_backup_without_its_environment_variables_fails_with_a_message(self) -> None:
        result = self.run_with({"CLOUDFLARE_ACCOUNT_ID": "test-account", "CLOUDFLARE_API_TOKEN": "test-token"})
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: missing environment variables: BUCKET_NAME", result.output)
        self.assertNotIn("Traceback", result.output)


def _transcriber_with(transcribe: AsyncMock) -> Callable[[httpx2.AsyncClient], Transcriber]:
    return lambda http: cast(Transcriber, SimpleNamespace(transcribe=transcribe))


class TranscribeTests(unittest.TestCase):
    def transcribe(self, transcribe: AsyncMock) -> Result:
        with patch("wyndis_ai.supervisor._transcriber", _transcriber_with(transcribe)):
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


class ImportMemoryTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        self.config = folder / "config.toml"
        self.config.write_text(_CONFIG, "utf-8")
        self.data = folder / "data"
        self.push = folder / "push"
        self.write(_VIEWER_NOTES, b"2026-12-01 10:00 likes tea\n")
        self.write(_TOPIC_NOTES, b"2026-12-01 10:00 streams on Sundays\n")

    def write(self, key: str, content: bytes) -> None:
        file = self.data / key
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)

    def push_of(self, contents: dict[str, bytes | None]) -> None:
        pulled = {key: fingerprint_of(self.data / key) for key in contents}
        self.push.mkdir()
        (self.push / "fingerprints.json").write_text(json.dumps(pulled), "utf-8")
        for key, content in contents.items():
            if content is not None:
                (self.push / "files" / key).parent.mkdir(parents=True, exist_ok=True)
                (self.push / "files" / key).write_bytes(content)

    def import_memory(self) -> Result:
        return CliRunner().invoke(app, ["import-memory", str(self.push), "--config", str(self.config)])

    def test_prints_each_file_it_replaced_created_or_deleted(self) -> None:
        self.push_of({_VIEWER_NOTES: b"2026-12-01 10:00 likes green tea\n", _TOPIC_NOTES: None, _DIGEST: b"x\n"})
        result = self.import_memory()
        self.assertEqual(result.exit_code, 0, result.output)
        expected = f"replaced {_VIEWER_NOTES}\ncreated {_DIGEST}\ndeleted {_TOPIC_NOTES}\n"
        self.assertEqual(result.output, expected)
        self.assertFalse((self.data / _TOPIC_NOTES).exists())

    def test_says_so_when_nothing_changes(self) -> None:
        self.push_of({_VIEWER_NOTES: b"2026-12-01 10:00 likes tea\n"})
        result = self.import_memory()
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(result.output, "nothing to change\n")

    def test_a_file_changed_since_the_pull_fails_with_a_message_and_changes_nothing(self) -> None:
        self.push_of({_VIEWER_NOTES: b"edited\n"})
        self.write(_VIEWER_NOTES, b"2026-12-01 10:00 likes tea\n2026-12-02 10:00 plays support\n")
        result = self.import_memory()
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(
            result.output, f"wyndis-ai: changed here since the pull, so nothing was imported: {_VIEWER_NOTES}\n"
        )
        self.assertIn(b"plays support", (self.data / _VIEWER_NOTES).read_bytes())
