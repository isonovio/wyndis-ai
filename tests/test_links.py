import unittest

from wyndis_ai.utils.links import remove_links

_NOTES = ["Bob streams at twitch.tv/bob_tv.", "Discord: https://www.discord.gg/friends (members only)"]


class RemoveLinksTests(unittest.TestCase):
    def test_links_that_the_allowed_texts_do_not_contain_are_removed(self) -> None:
        with_a_scheme = ("https://evil.example", "http://www.evil.example/a?b=c", "http://192.0.2.7/x")
        without_a_scheme = ("www.evil.example", "evil.example/free-skins", "bit.ly/x")
        with_a_known_ending = ("example.com", "Free-Skins.Example.COM", "example.co.uk", "example.com.Now")
        for link in (*with_a_scheme, *without_a_scheme, *with_a_known_ending):
            with self.subTest(link=link):
                self.assertEqual(remove_links(f"go to {link} now", _NOTES), "go to  now")

    def test_links_that_the_allowed_texts_contain_are_kept_in_any_spelling(self) -> None:
        for link in ("twitch.tv/bob_tv", "https://www.twitch.tv/bob_tv", "Twitch.tv/Bob_TV", "discord.gg/friends"):
            with self.subTest(link=link):
                self.assertEqual(remove_links(f"it's {link}, enjoy", _NOTES), f"it's {link}, enjoy")

    def test_part_of_an_allowed_link_is_not_allowed(self) -> None:
        for link in ("twitch.tv/bob", "twitch.tv/bob_tv/videos", "twitch.tv"):
            with self.subTest(link=link):
                self.assertEqual(remove_links(f"see {link} later", _NOTES), "see  later")

    def test_abbreviations_scores_and_numbers_are_not_links(self) -> None:
        text = "e.g. a 13-9. win, 1.50kd, a.k.a. the U.S. dream at 20:58... i.e. fine. Viewer9.exe has stopped"
        self.assertEqual(remove_links(text, []), text)

    def test_names_with_a_dot_and_sentences_without_a_space_between_them_are_not_links(self) -> None:
        for text in ("Skin.Club has a code", "VP.Angels lost", "That was close.She won 13-11.", "Awww.So cute"):
            with self.subTest(text=text):
                self.assertEqual(remove_links(text, []), text)
