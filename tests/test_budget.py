import unittest

from wyndis_ai.utils.budget import newest_within


class NewestWithinTests(unittest.TestCase):
    def test_keeps_the_last_texts_that_fit_in_the_order_they_came(self) -> None:
        texts = ["aaa", "bb", "cc", "d"]
        for max_characters, kept in ((8, texts), (7, ["bb", "cc", "d"]), (3, ["cc", "d"]), (1, ["d"])):
            with self.subTest(max_characters=max_characters):
                self.assertEqual(newest_within(texts, max_characters), kept)

    def test_stops_at_the_first_text_that_does_not_fit_even_if_an_older_one_would(self) -> None:
        self.assertEqual(newest_within(["a", "bbbbb", "cc"], 4), ["cc"])
