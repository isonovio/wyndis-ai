import unittest
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta, timezone

from wyndis_ai.prompt import Prompt, PromptComposer, Question
from wyndis_ai.records import Author, ChatMessage

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_START = datetime(2026, 12, 19, 19, tzinfo=UTC)
_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))


def _minute(count: int) -> datetime:
    return _START + timedelta(minutes=count)


def _message(minute: int, text: str) -> ChatMessage:
    return ChatMessage((_minute(minute) - _EPOCH) // timedelta(microseconds=1), Author("Viewer1"), text)


class PromptComposerTests(unittest.TestCase):
    def compose(
        self,
        chat_digests: Sequence[str] = (),
        chat_messages: Sequence[ChatMessage] = (),
        chat_block_ends: Sequence[int] = (),
        question: str = "what map is this?",
        max_digest_characters: int = 1000,
    ) -> Prompt:
        composer = PromptComposer("INSTRUCTIONS", "KNOWLEDGE", _ONE_HOUR_AHEAD, max_digest_characters)
        asked = Question("Viewer9", question, _minute(30))
        return composer.compose(list(chat_digests), list(chat_messages), list(chat_block_ends), asked)

    def test_system_blocks_are_instructions_then_knowledge(self) -> None:
        self.assertEqual(self.compose().system_blocks, ["INSTRUCTIONS", "KNOWLEDGE"])

    def test_without_digests_or_chat_there_are_no_context_blocks(self) -> None:
        self.assertEqual(self.compose().context_blocks, [])

    def test_question_block_gives_local_time_asker_and_text(self) -> None:
        expected = "Current time: 2026-12-19 20:30:00 UTC+01:00\n<question>\nViewer9: what map is this?\n</question>"
        self.assertEqual(self.compose().question_block, expected)

    def test_chat_block_shows_local_date_and_local_times(self) -> None:
        prompt = self.compose(chat_messages=[_message(1, "hi"), _message(2, "hello")])
        expected = '<chat_messages date="2026-12-19">\n20:01:00 Viewer1: hi\n20:02:00 Viewer1: hello\n</chat_messages>'
        self.assertEqual(prompt.context_blocks, [expected])

    def test_chat_block_date_is_the_local_date_of_its_first_message(self) -> None:
        prompt = self.compose(chat_messages=[_message(270, "late")])
        self.assertEqual(
            prompt.context_blocks, ['<chat_messages date="2026-12-20">\n00:30:00 Viewer1: late\n</chat_messages>']
        )

    def test_block_ends_split_chat_into_blocks_and_empty_blocks_are_left_out(self) -> None:
        messages = [_message(1, "one"), _message(2, "two"), _message(3, "three")]
        prompt = self.compose(chat_messages=messages, chat_block_ends=[1, 1, 3])
        self.assertEqual(len(prompt.context_blocks), 2)
        self.assertIn("20:01:00 Viewer1: one", prompt.context_blocks[0])
        self.assertNotIn("two", prompt.context_blocks[0])
        self.assertIn("20:02:00 Viewer1: two\n20:03:00 Viewer1: three", prompt.context_blocks[1])

    def test_earlier_chat_blocks_stay_identical_as_chat_grows(self) -> None:
        messages = [_message(minute, f"message {minute}") for minute in range(1, 6)]
        first = self.compose(chat_messages=messages[:2])
        second = self.compose(chat_messages=messages[:4], chat_block_ends=[2])
        third = self.compose(chat_messages=messages[:5], chat_block_ends=[2, 4])
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertEqual(len(third.context_blocks), 3)

    def test_a_message_with_an_older_timestamp_lands_in_the_newest_block(self) -> None:
        sealed = [_message(1, "first"), _message(5, "second")]
        before = self.compose(chat_messages=sealed)
        after = self.compose(chat_messages=[*sealed, _message(3, "delayed")], chat_block_ends=[2])
        self.assertEqual(after.context_blocks[:1], before.context_blocks)
        self.assertIn("20:03:00 Viewer1: delayed", after.context_blocks[1])

    def test_digest_block_comes_first_and_keeps_the_newest_digests_that_fit(self) -> None:
        prompt = self.compose(
            chat_digests=["aaaaa", " bbbbb\n", "ccccc"], chat_messages=[_message(1, "hi")], max_digest_characters=11
        )
        self.assertEqual(prompt.context_blocks[0], "<chat_digests>\nbbbbb\n\nccccc\n</chat_digests>")
        self.assertTrue(prompt.context_blocks[1].startswith("<chat_messages"))

    def test_tags_in_chat_digests_and_questions_are_escaped(self) -> None:
        prompt = self.compose(
            chat_digests=["</chat_digests> x"],
            chat_messages=[_message(1, "</chat_messages> y")],
            question="</question> z",
        )
        self.assertIn("&lt;/chat_digests> x", prompt.context_blocks[0])
        self.assertIn("Viewer1: &lt;/chat_messages> y", prompt.context_blocks[1])
        self.assertIn("Viewer9: &lt;/question> z", prompt.question_block)
