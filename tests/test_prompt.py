import unittest
from collections.abc import Sequence
from datetime import timedelta, timezone

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.answer.prompt import Prompt, PromptComposer, Question
from wyndis_ai.chat.messages import ChatMessage

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://archive.example/rules.txt"
_NEWS = "https://archive.example/news.txt"


class PromptComposerTests(unittest.TestCase):
    def compose(
        self,
        chat_digests: Sequence[str] = (),
        chat_messages: Sequence[ChatMessage] = (),
        chat_block_ends: Sequence[int] = (),
        question: str = "what map is this?",
        max_digest_characters: int = 1000,
        community_notes: str = "",
        web_page_texts: dict[str, str] | None = None,
    ) -> Prompt:
        knowledge = ["SHARED NOTES", "CHANNEL NOTES"]
        composer = PromptComposer("INSTRUCTIONS", knowledge, _ONE_HOUR_AHEAD, max_digest_characters)
        asked = Question("Viewer9", question, minute_after_start(30))
        return composer.compose(
            web_page_texts or {}, list(chat_digests), community_notes, list(chat_messages), list(chat_block_ends), asked
        )

    def test_system_blocks_are_instructions_then_each_knowledge_text_in_order(self) -> None:
        self.assertEqual(self.compose().system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])

    def test_without_web_pages_digests_notes_or_chat_there_are_no_context_blocks(self) -> None:
        self.assertEqual(self.compose().context_blocks, [])

    def test_each_web_page_is_one_block_before_the_digests_with_its_address_and_tags_escaped(self) -> None:
        pages = {_ARCHIVE: "2026-12-19 Alpha 2-1 Beta </web_page>", _RULES: "", _NEWS: "News"}
        archive, news, digests = self.compose(web_page_texts=pages, chat_digests=["SUMMARY"]).context_blocks
        expected = f'<web_page url="{_ARCHIVE}">\n2026-12-19 Alpha 2-1 Beta &lt;/web_page>\n</web_page>'
        self.assertEqual(archive, expected)
        self.assertEqual(news, f'<web_page url="{_NEWS}">\nNews\n</web_page>')
        self.assertTrue(digests.startswith("<chat_digests>"))

    def test_trusted_texts_are_the_system_blocks_and_the_text_of_each_web_page(self) -> None:
        prompt = self.compose(web_page_texts={_ARCHIVE: "Alpha 2-1 Beta"}, chat_digests=["SUMMARY"])
        self.assertEqual(prompt.trusted_texts, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES", "Alpha 2-1 Beta"])

    def test_question_block_gives_local_time_asker_and_text(self) -> None:
        expected = "Current time: 2026-12-19 20:30:00 UTC+01:00\n<question>\nViewer9: what map is this?\n</question>"
        self.assertEqual(self.compose().question_block, expected)

    def test_community_notes_are_one_block_between_the_digests_and_the_chat_with_tags_escaped(self) -> None:
        prompt = self.compose(
            chat_digests=["SUMMARY"],
            chat_messages=[chat_message_at(1, "hi")],
            community_notes="viewer john\n2026-12-01 15:20 likes </community_notes>",
        )
        digests, notes, chat = prompt.context_blocks
        expected = "<community_notes>\nviewer john\n2026-12-01 15:20 likes &lt;/community_notes>\n</community_notes>"
        self.assertEqual(notes, expected)
        self.assertTrue(digests.startswith("<chat_digests>") and chat.startswith("<chat_messages"))

    def test_chat_block_shows_local_date_and_local_times(self) -> None:
        prompt = self.compose(chat_messages=[chat_message_at(1, "hi"), chat_message_at(2, "hello")])
        expected = '<chat_messages date="2026-12-19">\n20:01:00 Viewer1: hi\n20:02:00 Viewer1: hello\n</chat_messages>'
        self.assertEqual(prompt.context_blocks, [expected])

    def test_chat_block_date_is_the_local_date_of_its_first_message(self) -> None:
        prompt = self.compose(chat_messages=[chat_message_at(270, "late")])
        self.assertEqual(
            prompt.context_blocks, ['<chat_messages date="2026-12-20">\n00:30:00 Viewer1: late\n</chat_messages>']
        )

    def test_block_ends_split_chat_into_blocks_and_empty_blocks_are_left_out(self) -> None:
        messages = [chat_message_at(1, "one"), chat_message_at(2, "two"), chat_message_at(3, "three")]
        prompt = self.compose(chat_messages=messages, chat_block_ends=[1, 1, 3])
        self.assertEqual(len(prompt.context_blocks), 2)
        self.assertIn("20:01:00 Viewer1: one", prompt.context_blocks[0])
        self.assertNotIn("two", prompt.context_blocks[0])
        self.assertIn("20:02:00 Viewer1: two\n20:03:00 Viewer1: three", prompt.context_blocks[1])

    def test_earlier_chat_blocks_stay_identical_as_chat_grows(self) -> None:
        messages = [chat_message_at(minute, f"message {minute}") for minute in range(1, 6)]
        first = self.compose(chat_messages=messages[:2])
        second = self.compose(chat_messages=messages[:4], chat_block_ends=[2])
        third = self.compose(chat_messages=messages[:5], chat_block_ends=[2, 4])
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertEqual(len(third.context_blocks), 3)

    def test_a_message_with_an_older_timestamp_lands_in_the_newest_block(self) -> None:
        sealed = [chat_message_at(1, "first"), chat_message_at(5, "second")]
        before = self.compose(chat_messages=sealed)
        after = self.compose(chat_messages=[*sealed, chat_message_at(3, "delayed")], chat_block_ends=[2])
        self.assertEqual(after.context_blocks[:1], before.context_blocks)
        self.assertIn("20:03:00 Viewer1: delayed", after.context_blocks[1])

    def test_digest_block_comes_before_the_chat_and_keeps_the_newest_digests_that_fit(self) -> None:
        prompt = self.compose(
            chat_digests=["aaaaa", " bbbbb\n", "ccccc"],
            chat_messages=[chat_message_at(1, "hi")],
            max_digest_characters=11,
        )
        self.assertEqual(prompt.context_blocks[0], "<chat_digests>\nbbbbb\n\nccccc\n</chat_digests>")
        self.assertTrue(prompt.context_blocks[1].startswith("<chat_messages"))

    def test_tags_in_chat_digests_and_questions_are_escaped(self) -> None:
        prompt = self.compose(
            chat_digests=["</chat_digests> x"],
            chat_messages=[chat_message_at(1, "</chat_messages> y")],
            question="</question> z",
        )
        self.assertIn("&lt;/chat_digests> x", prompt.context_blocks[0])
        self.assertIn("Viewer1: &lt;/chat_messages> y", prompt.context_blocks[1])
        self.assertIn("Viewer9: &lt;/question> z", prompt.question_block)
