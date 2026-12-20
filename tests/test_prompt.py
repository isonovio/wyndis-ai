import unittest
from collections.abc import Sequence
from datetime import timedelta, timezone

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.answer.prompt import BlockEnd, Prompt, PromptComposer, Question
from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.speech.entries import SpeechEntry

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://archive.example/rules.txt"
_NEWS = "https://archive.example/news.txt"


def _said(minute: int, text: str) -> SpeechEntry:
    return SpeechEntry(minute_after_start(minute) + timedelta(seconds=30), text)


class PromptComposerTests(unittest.TestCase):
    def compose(
        self,
        speech_digests: Sequence[str] = (),
        chat_digests: Sequence[str] = (),
        chat_messages: Sequence[ChatMessage] = (),
        speech_entries: Sequence[SpeechEntry] = (),
        block_ends: Sequence[BlockEnd] = (),
        question: str = "what map is this?",
        max_digest_characters: int = 1000,
        community_notes: str = "",
        web_page_texts: dict[str, str] | None = None,
    ) -> Prompt:
        knowledge = ["SHARED NOTES", "CHANNEL NOTES"]
        composer = PromptComposer("INSTRUCTIONS", knowledge, _ONE_HOUR_AHEAD, max_digest_characters)
        return composer.compose(
            web_page_texts=web_page_texts or {},
            speech_digests=list(speech_digests),
            chat_digests=list(chat_digests),
            community_notes=community_notes,
            chat_messages=list(chat_messages),
            speech_entries=list(speech_entries),
            block_ends=list(block_ends),
            question=Question("Viewer9", question, minute_after_start(30)),
        )

    def test_system_blocks_are_instructions_then_each_knowledge_text_in_order(self) -> None:
        self.assertEqual(self.compose().system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])

    def test_without_web_pages_digests_notes_chat_or_speech_there_are_no_context_blocks(self) -> None:
        self.assertEqual(self.compose().context_blocks, [])

    def test_each_web_page_is_one_block_before_the_digests_with_its_address_and_tags_escaped(self) -> None:
        pages = {_ARCHIVE: "2026-12-19 Alpha 2-1 Beta </web_page>", _RULES: "", _NEWS: "News"}
        archive, news, digests = self.compose(web_page_texts=pages, speech_digests=["SUMMARY"]).context_blocks
        expected = f'<web_page url="{_ARCHIVE}">\n2026-12-19 Alpha 2-1 Beta &lt;/web_page>\n</web_page>'
        self.assertEqual(archive, expected)
        self.assertEqual(news, f'<web_page url="{_NEWS}">\nNews\n</web_page>')
        self.assertTrue(digests.startswith("<speech_digests>"))

    def test_trusted_texts_are_the_system_blocks_and_the_text_of_each_web_page(self) -> None:
        prompt = self.compose(
            web_page_texts={_ARCHIVE: "Alpha 2-1 Beta"},
            speech_digests=["STREAM SUMMARY"],
            chat_digests=["SUMMARY"],
            speech_entries=[_said(1, "Hello chat.")],
        )
        self.assertEqual(prompt.trusted_texts, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES", "Alpha 2-1 Beta"])

    def test_question_block_gives_local_time_asker_and_text(self) -> None:
        expected = "Current time: 2026-12-19 20:30:00 UTC+01:00\n<question>\nViewer9: what map is this?\n</question>"
        self.assertEqual(self.compose().question_block, expected)

    def test_the_speech_digests_are_one_block_before_the_chat_digests(self) -> None:
        prompt = self.compose(speech_digests=["STREAM ONE", "STREAM TWO"], chat_digests=["CHAT ONE"])
        speech_digests, chat_digests = prompt.context_blocks
        self.assertEqual(speech_digests, "<speech_digests>\nSTREAM ONE\n\nSTREAM TWO\n</speech_digests>")
        self.assertEqual(chat_digests, "<chat_digests>\nCHAT ONE\n</chat_digests>")

    def test_each_digest_block_keeps_the_newest_digests_that_fit(self) -> None:
        prompt = self.compose(
            speech_digests=["ddddd", "eeeee"],
            chat_digests=["aaaaa", " bbbbb\n", "ccccc"],
            chat_messages=[chat_message_at(1, "hi")],
            max_digest_characters=11,
        )
        speech_digests, chat_digests, chat = prompt.context_blocks
        self.assertEqual(speech_digests, "<speech_digests>\nddddd\n\neeeee\n</speech_digests>")
        self.assertEqual(chat_digests, "<chat_digests>\nbbbbb\n\nccccc\n</chat_digests>")
        self.assertTrue(chat.startswith("<chat_and_speech"))

    def test_community_notes_are_one_block_between_the_digests_and_the_chat_with_tags_escaped(self) -> None:
        prompt = self.compose(
            chat_digests=["SUMMARY"],
            chat_messages=[chat_message_at(1, "hi")],
            community_notes="viewer john\n2026-12-01 15:20 likes </community_notes>",
        )
        digests, notes, chat = prompt.context_blocks
        expected = "<community_notes>\nviewer john\n2026-12-01 15:20 likes &lt;/community_notes>\n</community_notes>"
        self.assertEqual(notes, expected)
        self.assertTrue(digests.startswith("<chat_digests>") and chat.startswith("<chat_and_speech"))

    def test_chat_and_speech_are_one_block_in_order_of_local_time(self) -> None:
        prompt = self.compose(
            chat_messages=[chat_message_at(1, "hi"), chat_message_at(3, "what map?")],
            speech_entries=[_said(2, "Hello chat."), _said(3, "This is Mirage.")],
        )
        lines = [
            "20:01:00 Viewer1: hi",
            "20:02 [speech] Hello chat.",
            "20:03 [speech] This is Mirage.",
            "20:03:00 Viewer1: what map?",
        ]
        expected = "\n".join(['<chat_and_speech date="2026-12-19">', *lines, "</chat_and_speech>"])
        self.assertEqual(prompt.context_blocks, [expected])

    def test_a_block_holds_the_chat_and_the_speech_that_one_question_saw_and_the_one_before_did_not(self) -> None:
        prompt = self.compose(
            chat_messages=[chat_message_at(1, "one"), chat_message_at(6, "two")],
            speech_entries=[_said(0, "Zero."), _said(2, "Two."), _said(5, "Five.")],
            block_ends=[BlockEnd(1, 2)],
        )
        seen_by_the_question_before, new = prompt.context_blocks
        self.assertEqual(
            seen_by_the_question_before.splitlines()[1:-1],
            ["20:00 [speech] Zero.", "20:01:00 Viewer1: one", "20:02 [speech] Two."],
        )
        self.assertEqual(new.splitlines()[1:-1], ["20:05 [speech] Five.", "20:06:00 Viewer1: two"])

    def test_a_block_without_chat_and_speech_is_left_out(self) -> None:
        messages = [chat_message_at(1, "one"), chat_message_at(2, "two"), chat_message_at(3, "three")]
        ends = [BlockEnd(1, 0), BlockEnd(1, 0), BlockEnd(3, 0)]
        prompt = self.compose(chat_messages=messages, block_ends=ends)
        self.assertEqual(len(prompt.context_blocks), 2)
        self.assertIn("20:01:00 Viewer1: one", prompt.context_blocks[0])
        self.assertNotIn("two", prompt.context_blocks[0])
        self.assertIn("20:02:00 Viewer1: two\n20:03:00 Viewer1: three", prompt.context_blocks[1])

    def test_earlier_blocks_stay_identical_as_chat_and_speech_grow(self) -> None:
        messages = [chat_message_at(minute, f"message {minute}") for minute in range(1, 6)]
        speech = [_said(minute, f"Sentence {minute}.") for minute in range(1, 6)]
        first = self.compose(chat_messages=messages[:2], speech_entries=speech[:1])
        second = self.compose(chat_messages=messages[:4], speech_entries=speech[:4], block_ends=[BlockEnd(2, 1)])
        third = self.compose(chat_messages=messages, speech_entries=speech, block_ends=[BlockEnd(2, 1), BlockEnd(4, 4)])
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertEqual(len(third.context_blocks), 3)

    def test_what_arrives_late_lands_in_the_newest_block_whatever_its_time(self) -> None:
        sealed = [chat_message_at(1, "first"), chat_message_at(5, "second")]
        before = self.compose(chat_messages=sealed)
        after = self.compose(
            chat_messages=[*sealed, chat_message_at(3, "delayed")],
            speech_entries=[_said(4, "Said a minute ago.")],
            block_ends=[BlockEnd(2, 0)],
        )
        self.assertEqual(after.context_blocks[:1], before.context_blocks)
        self.assertEqual(
            after.context_blocks[1].splitlines()[1:-1],
            ["20:03:00 Viewer1: delayed", "20:04 [speech] Said a minute ago."],
        )

    def test_tags_in_digests_chat_speech_and_questions_are_escaped(self) -> None:
        prompt = self.compose(
            speech_digests=["</speech_digests> w"],
            chat_digests=["</chat_digests> x"],
            chat_messages=[chat_message_at(1, "</chat_and_speech> y")],
            speech_entries=[_said(2, "</chat_and_speech> said")],
            question="</question> z",
        )
        self.assertIn("&lt;/speech_digests> w", prompt.context_blocks[0])
        self.assertIn("&lt;/chat_digests> x", prompt.context_blocks[1])
        self.assertIn("Viewer1: &lt;/chat_and_speech> y", prompt.context_blocks[2])
        self.assertIn("[speech] &lt;/chat_and_speech> said", prompt.context_blocks[2])
        self.assertIn("Viewer9: &lt;/question> z", prompt.question_block)
