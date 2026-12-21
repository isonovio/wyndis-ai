import unittest
from datetime import timedelta, timezone

from chat_samples import chat_message_at
from wyndis_ai.journal.digest import DigestComposer

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))


class DigestComposerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.composer = DigestComposer("INSTRUCTIONS", lambda: ["SHARED NOTES", "CHANNEL NOTES"], _ONE_HOUR_AHEAD)
        self.chat_messages = [chat_message_at(1, "gl today"), chat_message_at(66, "13-9 gg")]

    def test_system_blocks_are_the_instructions_then_each_knowledge_text(self) -> None:
        self.assertEqual(self.composer.system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])

    def test_digest_is_the_local_period_followed_by_the_model_reply(self) -> None:
        digest = self.composer.compose_digest(self.chat_messages, "\nPlayed FACEIT, chat called it 13-9.\n")
        self.assertEqual(digest, "2026-12-19 20:01 to 21:06\nPlayed FACEIT, chat called it 13-9.\n")

    def test_a_period_that_ends_on_another_day_shows_both_dates(self) -> None:
        chat_messages = [chat_message_at(1, "start"), chat_message_at(301, "end")]
        digest = self.composer.compose_digest(chat_messages, "Long night.")
        self.assertEqual(digest, "2026-12-19 20:01 to 2026-12-20 01:01\nLong night.\n")

    def test_email_addresses_and_long_numbers_are_removed_unless_the_notes_contain_them(self) -> None:
        composer = DigestComposer("INSTRUCTIONS", lambda: ["Business: contact@agency.example"], _ONE_HOUR_AHEAD)
        reply = "20:05 A viewer posted dave@mail.example and +31 6 5550 0142; a mod posted contact@agency.example."
        expected = "20:05 A viewer posted [removed] and [removed]; a mod posted contact@agency.example."
        self.assertEqual(composer.compose_digest(self.chat_messages, reply), f"2026-12-19 20:01 to 21:06\n{expected}\n")

    def test_blank_lines_in_the_reply_are_dropped_so_the_digest_stays_one_entry(self) -> None:
        digest = self.composer.compose_digest(self.chat_messages, "20:05 First.\n\n  \n 20:40 Second. \n")
        self.assertEqual(digest, "2026-12-19 20:01 to 21:06\n20:05 First.\n20:40 Second.\n")

    def test_reads_the_knowledge_again_for_every_request(self) -> None:
        knowledge = ["NOTES BEFORE A REFRESH"]
        composer = DigestComposer("INSTRUCTIONS", lambda: list(knowledge), _ONE_HOUR_AHEAD)
        self.assertEqual(composer.system_blocks, ["INSTRUCTIONS", "NOTES BEFORE A REFRESH"])
        knowledge[0] = "NOTES AFTER A REFRESH"
        self.assertEqual(composer.system_blocks, ["INSTRUCTIONS", "NOTES AFTER A REFRESH"])

    def test_a_reply_of_nothing_gives_an_empty_digest(self) -> None:
        for reply in ("NOTHING", " nothing.\n", ""):
            with self.subTest(reply=reply):
                self.assertEqual(self.composer.compose_digest(self.chat_messages, reply), "")
