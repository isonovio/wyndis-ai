import unittest

from wyndis_ai.utils.redaction import remove_emails_and_long_numbers


def _redacted(text: str) -> str:
    return remove_emails_and_long_numbers(text, [])


class RemoveEmailsAndLongNumbersTests(unittest.TestCase):
    def test_email_addresses_are_removed(self) -> None:
        self.assertEqual(_redacted("mail bob.smith+tv@example.co.uk, ok?"), "mail [removed], ok?")
        self.assertEqual(_redacted("it's alice_99@mail.example."), "it's [removed].")

    def test_phone_numbers_are_removed_however_they_are_grouped(self) -> None:
        numbers = (
            "+31 6 5550 0142",
            "(555) 010-0199",
            "555-010-0199",
            "06-55500142",
            "0655500142",
            "06 55 50 01 42",
            "06.55.50.01.42",
            "0470 55 50 01",
        )
        for number in numbers:
            with self.subTest(number=number):
                self.assertEqual(_redacted(f"call {number} tonight"), "call [removed] tonight")

    def test_a_number_glued_to_punctuation_is_still_removed(self) -> None:
        self.assertEqual(
            _redacted("tel:0655500142, nr.0655500142 (+31 6 5550 0142)"), "tel:[removed], nr.[removed] ([removed])"
        )

    def test_other_long_numbers_are_removed(self) -> None:
        self.assertEqual(
            _redacted("passport 123456789, card 4111 1111 1111 1111."), "passport [removed], card [removed]."
        )
        self.assertEqual(_redacted("my ip is 192.168.100.200"), "my ip is [removed]")

    def test_dates_times_scores_and_short_numbers_stay(self) -> None:
        harmless = (
            "2026-12-19 18:03 to 19:45",
            "on 19-12-2026 and 24.12.2026 at 20:00",
            "they won 13-9 13-11 16-14",
            "maps went 13-11 16-14 13-10",
            "13:9 then 2-0, top 5 in 2025",
            "elo 2543, 100 000 followers, 1 000 000 points",
            "from 2024-2026 with 25 30 18 kills",
        )
        for text in harmless:
            with self.subTest(text=text):
                self.assertEqual(_redacted(text), text)

    def test_digits_that_are_part_of_a_name_stay(self) -> None:
        text = "@viewer12345678 and user_8492013 and justinfan0123456789abc"
        self.assertEqual(_redacted(text), text)

    def test_what_an_allowed_text_contains_stays(self) -> None:
        notes = ["Business: contact@agency.example or +31 20 555 0100."]
        text = "Write to contact@agency.example or call +31 20 555 0100, not other@agency.example or +31 20 555 0101"
        expected = "Write to contact@agency.example or call +31 20 555 0100, not [removed] or [removed]"
        self.assertEqual(remove_emails_and_long_numbers(text, notes), expected)

    def test_text_without_any_is_unchanged(self) -> None:
        text = "@Viewer9 They're on Mirage, 9-6 up. Rooting for a 13-6 finish!"
        self.assertEqual(_redacted(text), text)
