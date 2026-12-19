import tempfile
import unittest
from pathlib import Path

from typer.testing import CliRunner, Result

from chat_samples import chat_line, chat_message_at, minute_after_start
from wyndis_ai.cli import app
from wyndis_ai.segments import Segments

_CONFIG = """
instructions_file = "instructions.md"
data_dir = "data"

[[channels]]
name = "alice"
knowledge_file = "alice.md"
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
        Segments(folder / "data" / "alice").start_segment(minute_after_start(0)).chat.write_bytes(lines)

    def replay(self, *arguments: str, channel: str = "alice") -> Result:
        command = ["replay", "--config", str(self.config), "--channel", channel, *arguments, "what map is this?"]
        return CliRunner().invoke(app, command)

    def test_prints_every_block_of_the_prompt(self) -> None:
        result = self.replay("--at", "2026-12-19T20:10:00", "--asker", "Viewer9")
        self.assertEqual(result.exit_code, 0, result.output)
        expected = (
            "=== system 1/2\nINSTRUCTIONS\n"
            "=== system 2/2\nKNOWLEDGE\n"
            '=== context 1/1\n<chat_messages date="2026-12-19">\n20:01:00 Viewer1: early\n</chat_messages>\n'
            "=== question\nCurrent time: 2026-12-19 20:10:00 CET\n<question>\nViewer9: what map is this?\n</question>\n"
        )
        self.assertEqual(result.output, expected)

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
