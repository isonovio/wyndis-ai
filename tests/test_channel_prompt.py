import tempfile
import unittest
from pathlib import Path

from chat_samples import chat_line, chat_message_at, minute_after_start
from wyndis_ai.answer.channel_prompt import ChannelPromptComposer
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import Prompt, Question
from wyndis_ai.channel import Channel
from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.notes.statements import Statement, Topic, Viewer
from wyndis_ai.notes.store import Notes
from wyndis_ai.web_mirror.store import WebMirror

_ARCHIVE = "https://archive.example/summary.txt"


class ChannelPromptComposerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        (folder / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (folder / "shared.md").write_text("SHARED NOTES\n", "utf-8")
        (folder / "alice.md").write_text("CHANNEL NOTES\n", "utf-8")
        knowledge_files = [str(folder / "shared.md"), str(folder / "alice.md")]
        channel = Channel("alice", "https://www.twitch.tv/alice_tv", knowledge_files, "Europe/Amsterdam", [_ARCHIVE])
        self.segments = Segments(folder / "chat", ChatMessage.parse)
        config = AnswerConfig(str(folder / "instructions.md"))
        self.notes = Notes(folder / "notes", channel.zone_info)
        self.web_mirror = WebMirror(folder / "web-mirror")
        self.composer = ChannelPromptComposer(config, channel, self.segments, self.notes, self.web_mirror)

    def compose_at(self, minute: int) -> Prompt:
        return self.composer.compose(Question("Viewer9", "what map is this?", minute_after_start(minute)))

    def append_chat(self, segment: Segment[ChatMessage], minute: int, text: str) -> None:
        with segment.file.open("ab") as chat:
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

    def test_the_mirrored_copy_of_a_web_page_is_the_first_block_and_its_text_is_trusted(self) -> None:
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(-60)), "SUMMARY")
        self.assertEqual(len(self.compose_at(5).context_blocks), 1)
        self.web_mirror.save(_ARCHIVE, "2026-12-19 Alpha 2-1 Beta\n")
        prompt = self.compose_at(5)
        web_page, digests = prompt.context_blocks
        self.assertEqual(web_page, f'<web_page url="{_ARCHIVE}">\n2026-12-19 Alpha 2-1 Beta\n</web_page>')
        self.assertIn("SUMMARY", digests)
        self.assertEqual(prompt.trusted_texts, [*prompt.system_blocks, "2026-12-19 Alpha 2-1 Beta"])

    def write_notes(self) -> None:
        at = minute_after_start(-600)
        self.notes.append(
            [
                Statement(Viewer("200000001", "viewer1"), at, "comes from Germany"),
                Statement(Viewer("300000009", "someone_else"), at, "comes from Peru"),
                Statement(Topic("running-jokes"), at, "gg after every round"),
            ]
        )

    def test_all_notes_are_one_block_between_the_digests_and_the_chat(self) -> None:
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(-60)), "SUMMARY")
        self.append_chat(self.segments.start_segment(minute_after_start(0)), 1, "hi")
        self.write_notes()
        digests, notes, chat = self.compose_at(5).context_blocks
        expected = (
            "<community_notes>\n"
            "topic running-jokes\n2026-12-19 10:00 gg after every round\n\n"
            "viewer someone_else\n2026-12-19 10:00 comes from Peru\n\n"
            "viewer viewer1\n2026-12-19 10:00 comes from Germany\n"
            "</community_notes>"
        )
        self.assertEqual(notes, expected)
        self.assertTrue(digests.startswith("<chat_digests>") and chat.startswith("<chat_messages"))

    def test_the_context_is_the_same_whoever_asks(self) -> None:
        self.append_chat(self.segments.start_segment(minute_after_start(0)), 1, "hi")
        self.write_notes()
        asked_at = minute_after_start(5)
        by_one = self.composer.compose(Question("Viewer1", "where am I from?", asked_at))
        by_another = self.composer.compose(Question("someone_else", "what map is this?", asked_at))
        self.assertEqual(by_another.context_blocks, by_one.context_blocks)
        self.assertEqual(len(by_one.context_blocks), 2)
