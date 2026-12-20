import tempfile
import unittest
from pathlib import Path

from chat_samples import chat_line, chat_message_at, minute_after_start
from wyndis_ai.answer.channel_prompt import ChannelPromptComposer
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import Prompt, Question
from wyndis_ai.channel import Channel
from wyndis_ai.chat.segments import Segment, Segments
from wyndis_ai.notes.statements import Statement, Topic, Viewer
from wyndis_ai.notes.store import Notes


class ChannelPromptComposerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (folder / "shared.md").write_text("SHARED NOTES\n", "utf-8")
        (folder / "alice.md").write_text("CHANNEL NOTES\n", "utf-8")
        knowledge_files = [str(folder / "shared.md"), str(folder / "alice.md")]
        channel = Channel("alice", "https://www.twitch.tv/alice_tv", knowledge_files, "Europe/Amsterdam")
        self.segments = Segments(folder / "chat")
        config = AnswerConfig(str(folder / "instructions.md"))
        self.notes = Notes(folder / "notes", channel.zone_info)
        self.composer = ChannelPromptComposer(config, channel, self.segments, self.notes)

    def compose_at(self, minute: int) -> Prompt:
        return self.composer.compose(Question("Viewer9", "what map is this?", minute_after_start(minute)))

    def append_chat(self, segment: Segment, minute: int, text: str) -> None:
        with segment.chat.open("ab") as chat:
            chat.write(chat_line(chat_message_at(minute, text)))

    def test_reads_the_channel_files_and_chat_up_to_the_time_of_the_question(self) -> None:
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(0)), "SUMMARY")
        current = self.segments.start_segment(minute_after_start(60))
        self.append_chat(current, 61, "early")
        self.append_chat(current, 90, "late")
        prompt = self.compose_at(70)
        self.assertEqual(prompt.system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])
        digests, chat = prompt.context_blocks
        self.assertIn("SUMMARY", digests)
        self.assertIn("21:01:00 Viewer1: early", chat)
        self.assertNotIn("late", chat)
        self.assertIn("Current time: 2026-12-19 21:10:00 CET", prompt.question_block)

    def test_chat_that_arrives_between_questions_forms_a_new_block_after_the_earlier_ones(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.append_chat(segment, 1, "one")
        first = self.compose_at(5)
        self.append_chat(segment, 6, "two")
        second = self.compose_at(10)
        self.append_chat(segment, 11, "three")
        third = self.compose_at(15)
        self.assertEqual(len(first.context_blocks), 1)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertIn("three", third.context_blocks[2])

    def test_a_question_without_new_chat_reuses_the_same_blocks(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.append_chat(segment, 1, "one")
        self.assertEqual(self.compose_at(10).context_blocks, self.compose_at(5).context_blocks)

    def test_blocks_carry_over_when_a_new_segment_starts_before_the_old_one_is_digested(self) -> None:
        closed = self.segments.start_segment(minute_after_start(0))
        self.append_chat(closed, 1, "one")
        first = self.compose_at(5)
        self.append_chat(self.segments.start_segment(minute_after_start(60)), 61, "two")
        second = self.compose_at(65)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(len(second.context_blocks), 2)

    def test_blocks_start_over_once_the_first_live_segment_has_been_digested(self) -> None:
        closed = self.segments.start_segment(minute_after_start(0))
        self.append_chat(closed, 1, "one")
        current = self.segments.start_segment(minute_after_start(60))
        self.append_chat(current, 61, "two")
        self.compose_at(65)
        self.segments.record_digest_of(closed, "SUMMARY")
        self.append_chat(current, 66, "three")
        digests, chat = self.compose_at(70).context_blocks
        self.assertIn("SUMMARY", digests)
        self.assertIn("21:01:00 Viewer1: two\n21:06:00 Viewer1: three", chat)
        self.assertNotIn("one", chat)

    def test_without_chat_there_is_no_chat_block_before_or_after_chat_arrives(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.assertEqual(self.compose_at(5).context_blocks, [])
        self.append_chat(segment, 6, "one")
        self.assertEqual(len(self.compose_at(10).context_blocks), 1)

    def test_notes_about_the_topics_and_the_people_in_chat_go_before_the_question(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.append_chat(segment, 1, "hi")
        at = minute_after_start(-600)
        self.notes.append(
            [
                Statement(Viewer("200000001", "viewer1"), at, "comes from Germany"),
                Statement(Viewer("300000009", "someone_else"), at, "comes from Peru"),
                Statement(Topic("running-jokes"), at, "gg after every round"),
            ]
        )
        prompt = self.compose_at(5)
        expected = (
            "<community_notes>\n"
            "topic running-jokes\n2026-12-19 10:00 gg after every round\n\n"
            "viewer Viewer1\n2026-12-19 10:00 comes from Germany\n\n"
            "viewer someone_else\n2026-12-19 10:00 comes from Peru\n"
            "</community_notes>"
        )
        self.assertEqual(prompt.notes_block, expected)
        self.assertTrue(prompt.uncached_block.startswith(expected) and prompt.uncached_block.endswith("</question>"))
        self.assertEqual(len(prompt.context_blocks), 1)

    def test_without_notes_the_prompt_has_no_notes_block(self) -> None:
        self.segments.start_segment(minute_after_start(0))
        self.assertEqual(self.compose_at(5).notes_block, "")
