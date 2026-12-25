import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from typer.testing import CliRunner, Result

from chat_samples import chat_line, chat_message_at, minute_after_start
from config_samples import CONFIG, write_config
from wyndis_ai.cli.app import app
from wyndis_ai.client.claude import Claude, ClaudeConfig, ClaudeResponse
from wyndis_ai.client.web import WebError
from wyndis_ai.journal.segments import Segments
from wyndis_ai.records.chat import parse_chat_line
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.state.folder import State

_ARCHIVE = "https://archive.example/summary.txt"

_ITS_CHANNELS = "Channels: twitch.tv/alice_tv. Local time: Europe/Amsterdam."
_CHAT_AND_SPEECH = '<chat_and_speech channel="twitch.tv/alice_tv" date="2026-12-19">'


class ReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = State(Path(temp.name))
        self.config = write_config(self.state.root)
        (self.state.root / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (self.state.root / "friends.md").write_text("KNOWLEDGE", "utf-8")
        lines = chat_line(chat_message_at(1, "early")) + chat_line(chat_message_at(30, "late"))
        segments = Segments(self.state.folder("chat/friends/alice"), parse_chat_line)
        segments.start_segment(minute_after_start(0)).file.write_bytes(lines)

    def replay(self, *arguments: str, channel: str = "alice") -> Result:
        command = ["replay", "--config", str(self.config), "--channel", channel, *arguments, "what map is this?"]
        return CliRunner().invoke(app, command)

    def test_prints_every_block_of_the_prompt(self) -> None:
        result = self.replay("--at", "2026-12-19T20:10:00", "--asker", "Viewer9")
        self.assertEqual(result.exit_code, 0, result.output)
        expected = (
            "=== system 1/3\nINSTRUCTIONS\n"
            "=== system 2/3\nKNOWLEDGE\n"
            f"=== system 3/3\n{_ITS_CHANNELS}\n"
            f"=== context 1/1\n{_CHAT_AND_SPEECH}\n20:01:00 Viewer1: early\n</chat_and_speech>\n"
            "=== question\nCurrent time: 2026-12-19 20:10:00 CET\nAsked in: twitch.tv/alice_tv\n"
            "Stream of twitch.tv/alice_tv: unknown\n"
            "Community notes about the asker: none\n"
            "<question>\nViewer9: what map is this?\n</question>\n"
        )
        self.assertEqual(result.output, expected)

    def test_prints_the_channel_s_speech_digests_and_its_speech_among_the_chat(self) -> None:
        segments = Segments(self.state.folder("speech/friends/alice"), SpeechEntry.parse)
        segments.record_digest_of(segments.start_segment(minute_after_start(-600)), "STREAM")
        said = [SpeechEntry(minute_after_start(minute), text) for minute, text in ((0, "Hello chat."), (2, "Nice."))]
        segments.start_segment(minute_after_start(0)).file.write_bytes(b"".join(entry.to_line() for entry in said))
        output = self.replay("--at", "2026-12-19T20:10").output
        lines = ["20:00 [speech] Hello chat.", "20:01:00 Viewer1: early", "20:02 [speech] Nice."]
        chat_and_speech = "\n".join([_CHAT_AND_SPEECH, *lines, "</chat_and_speech>"])
        speech_digests = '=== context 1/2\n<speech_digests channel="twitch.tv/alice_tv">\nSTREAM\n</speech_digests>\n'
        self.assertIn(f"{speech_digests}=== context 2/2\n{chat_and_speech}\n", output)

    def test_prints_the_notes_as_a_context_block_before_the_chat(self) -> None:
        notes = self.state.file_of("notes/friends/community.md")
        notes.parent.mkdir(parents=True)
        notes.write_text("2026-12-19 20:00 chat says gg after every round\n", "utf-8")
        output = self.replay("--at", "2026-12-19T20:10").output
        statements = "community\n2026-12-19 20:00 chat says gg after every round"
        notes_block = f"=== context 1/2\n<community_notes>\n{statements}\n</community_notes>\n"
        self.assertIn(f"{notes_block}=== context 2/2\n<chat_and_speech", output)

    def replay_with_a_reference_page(self, fetch_text: AsyncMock) -> Result:
        self.config.write_text(CONFIG + f'reference_files = ["{_ARCHIVE}"]\n', "utf-8")
        with patch("wyndis_ai.client.web.Web.fetch_text", fetch_text):
            return self.replay("--at", "2026-12-19T20:10")

    def test_fetches_a_reference_page_without_a_copy_once_and_prints_it_as_the_first_context_block(self) -> None:
        fetch_text = AsyncMock(return_value="2026-12-19 Alpha 2-1 Beta\n")
        reference = f'=== context 1/2\n<reference source="{_ARCHIVE}">\n2026-12-19 Alpha 2-1 Beta\n</reference>\n'
        for _ in range(2):
            output = self.replay_with_a_reference_page(fetch_text).output
            self.assertIn(f"{reference}=== context 2/2\n<chat_and_speech", output)
        fetch_text.assert_awaited_once_with(_ARCHIVE)

    def test_a_reference_page_that_cannot_be_fetched_is_left_out_with_a_warning(self) -> None:
        with self.assertLogs("wyndis_ai", "WARNING") as logs:
            result = self.replay_with_a_reference_page(AsyncMock(side_effect=WebError(f"{_ARCHIVE}: 503")))
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("=== context 1/1\n<chat_and_speech", result.output)
        self.assertEqual([record.getMessage() for record in logs.records], [f"not fetched: {_ARCHIVE}: 503"])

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
        with patch.object(Claude, "send_message", autospec=True, return_value=response) as send_message:
            result = self.send()
        self.assertEqual(result.exit_code, 0, result.output)
        expected = (
            "=== answer\nThey are on Mirage.\n"
            "=== usage\nmodel=claude-opus-5-5 stop_reason=end_turn "
            "uncached_input=40 cache_read=900 cache_write=0 output=25\n"
        )
        self.assertTrue(result.output.endswith(expected), result.output)
        assert send_message.await_args
        (claude,), sent = send_message.await_args
        self.assertEqual(claude.config, ClaudeConfig("claude-sonnet-5-6", "low"))
        self.assertEqual(sent["system_blocks"], ["INSTRUCTIONS", "KNOWLEDGE", _ITS_CHANNELS])
        self.assertEqual(len(sent["cached_user_blocks"]), 1)
        self.assertIn("<question>", sent["uncached_user_block"])

    def test_send_without_credentials_fails_with_a_message(self) -> None:
        result = self.send()
        self.assertEqual(result.exit_code, 1)
        self.assertIn("wyndis-ai: ", result.output)
        self.assertNotIn("Traceback", result.output)
