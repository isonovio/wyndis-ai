import tempfile
import unittest
from pathlib import Path

from chat_samples import chat_line, chat_message_at, minute_after_start
from wyndis_ai.channel_prompt import compose_channel_prompt
from wyndis_ai.config import Channel, Config
from wyndis_ai.prompt import Question
from wyndis_ai.segments import Segments


class ComposeChannelPromptTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (folder / "shared.md").write_text("SHARED NOTES\n", "utf-8")
        (folder / "alice.md").write_text("CHANNEL NOTES\n", "utf-8")
        knowledge_files = [str(folder / "shared.md"), str(folder / "alice.md")]
        self.channel = Channel("alice", knowledge_files, "Europe/Amsterdam")
        self.config = Config(str(folder / "instructions.md"), [self.channel], str(folder / "data"))
        self.segments = Segments(folder / "data" / "alice")

    def test_reads_the_channel_files_and_chat_up_to_the_time_of_the_question(self) -> None:
        self.segments.start_segment(minute_after_start(0)).digest_file.write_text("SUMMARY", "utf-8")
        early, late = chat_message_at(61, "early"), chat_message_at(90, "late")
        self.segments.start_segment(minute_after_start(60)).chat.write_bytes(chat_line(early) + chat_line(late))
        question = Question("Viewer9", "what map is this?", minute_after_start(70))
        prompt = compose_channel_prompt(self.config, self.channel, [], question)
        self.assertEqual(prompt.system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])
        digests, chat = prompt.context_blocks
        self.assertIn("SUMMARY", digests)
        self.assertIn("21:01:00 Viewer1: early", chat)
        self.assertNotIn("late", chat)
        self.assertIn("Current time: 2026-12-19 21:10:00 CET", prompt.question_block)

    def test_chat_block_ends_split_the_chat(self) -> None:
        lines = chat_line(chat_message_at(1, "one")) + chat_line(chat_message_at(2, "two"))
        self.segments.start_segment(minute_after_start(0)).chat.write_bytes(lines)
        question = Question("Viewer9", "what map is this?", minute_after_start(10))
        prompt = compose_channel_prompt(self.config, self.channel, [1], question)
        self.assertEqual(len(prompt.context_blocks), 2)
