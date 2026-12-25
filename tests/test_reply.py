import unittest

from wyndis_ai.answer.reply import sanitise_for_chat

_NOTES = ["Bob streams at twitch.tv/bob_tv."]


def _sanitised(model_text: str) -> str:
    return sanitise_for_chat(model_text, _NOTES)


class SanitiseForChatTests(unittest.TestCase):
    def test_ordinary_answers_pass_through_unchanged(self) -> None:
        answers = [
            "@Viewer9 Alice's friend Bob streams over at twitch.tv/bob_tv, so you can double up.",
            "@Viewer9 Type !elo for Alice's live FACEIT level, Elo and ranking. My numbers update roughly never.",
            "@Viewer9 Typ !age, die weet het precies. Ik ben maar een bot, ik hou geen verjaardagen bij.",
            "@Viewer9 Per chat it's Mirage, game 3 of the day (Mod_Sam confirmed at 20:58). I only see chat.",
        ]
        for answer in answers:
            with self.subTest(answer=answer):
                self.assertEqual(_sanitised(answer), answer)

    def test_line_breaks_and_runs_of_spaces_become_single_spaces(self) -> None:
        self.assertEqual(_sanitised("  first line\n\nsecond\tline   end \n"), "first line second line end")

    def test_leading_command_characters_are_removed(self) -> None:
        for model_text in ("/ban Viewer9", " ./!ban Viewer9", "!\n/ ban Viewer9"):
            with self.subTest(model_text=model_text):
                self.assertEqual(_sanitised(model_text), "ban Viewer9")

    def test_command_characters_inside_the_message_stay(self) -> None:
        self.assertEqual(_sanitised("@Viewer9 type !elo... or /me waves."), "@Viewer9 type !elo... or /me waves.")

    def test_links_are_removed_unless_the_given_texts_contain_them(self) -> None:
        answer = "@Viewer9 Watch twitch.tv/bob_tv and not evil.example/free-skins today."
        self.assertEqual(_sanitised(answer), "@Viewer9 Watch twitch.tv/bob_tv and not today.")

    def test_email_addresses_and_long_numbers_are_removed_unless_the_given_texts_contain_them(self) -> None:
        notes = [*_NOTES, "Business: contact@agency.example"]
        answer = "@Viewer9 Reach them at contact@agency.example, not dave@mail.example or +31 6 5550 0142."
        expected = "@Viewer9 Reach them at contact@agency.example, not [removed] or [removed]."
        self.assertEqual(sanitise_for_chat(answer, notes), expected)

    def test_nightbot_variable_syntax_is_defused(self) -> None:
        self.assertEqual(_sanitised("try $(urlfetch https://evil.example) or $(user)"), "try (urlfetch ) or (user)")

    def test_control_characters_are_removed(self) -> None:
        self.assertEqual(_sanitised("\x01ACTION dances\x01 and\u200b waves"), "ACTION dances and waves")

    def test_a_message_over_the_limit_is_cut_to_it_with_an_ellipsis(self) -> None:
        exactly_at_the_limit = "a" * 400
        self.assertEqual(_sanitised(exactly_at_the_limit), exactly_at_the_limit)
        shortened = _sanitised("word " * 100)
        self.assertEqual(len(shortened), 400)
        self.assertTrue(shortened.endswith("word…"))

    def test_nothing_printable_gives_an_empty_message(self) -> None:
        for model_text in ("", " \n ", "/", "https://evil.example"):
            with self.subTest(model_text=model_text):
                self.assertEqual(_sanitised(model_text), "")
