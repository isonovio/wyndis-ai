import unittest
from datetime import timedelta, timezone

from chat_samples import chat_message_at
from wyndis_ai.digest import DigestComposer

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))


class DigestComposerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.composer = DigestComposer("INSTRUCTIONS", ["SHARED NOTES", "CHANNEL NOTES"], _ONE_HOUR_AHEAD)
        self.chat_messages = [chat_message_at(1, "gl today"), chat_message_at(66, "13-9 gg")]

    def test_prompt_has_instructions_and_knowledge_as_system_blocks(self) -> None:
        prompt = self.composer.compose_prompt(self.chat_messages)
        self.assertEqual(prompt.system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])

    def test_prompt_puts_the_chat_and_the_request_in_one_uncached_block(self) -> None:
        prompt = self.composer.compose_prompt(self.chat_messages)
        expected = (
            '<chat_messages date="2026-12-19">\n'
            "20:01:00 Viewer1: gl today\n"
            "21:06:00 Viewer1: 13-9 gg\n"
            "</chat_messages>\n"
            "Write the digest of the chat above."
        )
        self.assertEqual(prompt.context_blocks, [])
        self.assertEqual(prompt.question_block, expected)

    def test_digest_is_the_local_period_followed_by_the_model_reply(self) -> None:
        digest = self.composer.compose_digest(self.chat_messages, "\nPlayed FACEIT, chat called it 13-9.\n")
        self.assertEqual(digest, "2026-12-19 20:01 to 21:06\nPlayed FACEIT, chat called it 13-9.\n")

    def test_a_period_that_ends_on_another_day_shows_both_dates(self) -> None:
        chat_messages = [chat_message_at(1, "start"), chat_message_at(301, "end")]
        digest = self.composer.compose_digest(chat_messages, "Long night.")
        self.assertEqual(digest, "2026-12-19 20:01 to 2026-12-20 01:01\nLong night.\n")

    def test_a_reply_of_nothing_gives_an_empty_digest(self) -> None:
        for reply in ("NOTHING", " nothing.\n", ""):
            with self.subTest(reply=reply):
                self.assertEqual(self.composer.compose_digest(self.chat_messages, reply), "")
