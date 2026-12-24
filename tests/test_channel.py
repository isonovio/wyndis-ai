import unittest

import msgspec

from wyndis_ai.core.channel import Channel, is_web_address

_ARCHIVE = "https://archive.example/summary.txt"
_ALICE: dict[str, object] = {
    "name": "alice",
    "url": "https://www.twitch.tv/Alice_TV",
    "knowledge_files": ["prompts/alice.md"],
}


def _channel(**fields: object) -> Channel:
    return msgspec.convert(_ALICE | fields, type=Channel)


class ChannelTests(unittest.TestCase):
    def test_a_web_address_is_one_that_starts_with_https(self) -> None:
        self.assertTrue(is_web_address(_ARCHIVE))
        self.assertFalse(is_web_address("prompts/alice.md"))

    def test_knows_its_lower_case_twitch_login(self) -> None:
        self.assertEqual(_channel().twitch_login, "alice_tv")

    def test_keeps_its_notes_under_its_own_name_unless_it_shares_them(self) -> None:
        self.assertEqual(_channel().notes_name, "alice")
        self.assertEqual(_channel(notes="twins").notes_name, "twins")
        with self.assertRaises(ValueError):
            _channel(notes="../twins")

    def test_rejects_a_source_that_is_empty_or_an_address_that_is_not_one_https_address(self) -> None:
        for source in ("http://archive.example/summary.txt", "https://a.example/a b", 'https://a.example/"x"', ""):
            for fields in ({"knowledge_files": ["prompts/alice.md", source]}, {"reference_files": [source]}):
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    _channel(**fields)

    def test_rejects_an_unknown_timezone(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown timezone: Mars/Olympus"):
            _channel(timezone="Mars/Olympus")

    def test_rejects_a_url_that_is_not_a_twitch_channel(self) -> None:
        for url in (
            "https://twitch.tv/alice_tv",
            "https://www.twitch.tv/alice_tv/videos",
            "https://www.youtube.com/@alice",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _channel(url=url)

    def test_rejects_a_name_with_other_characters(self) -> None:
        with self.assertRaises(ValueError):
            _channel(name="al ice")

    def test_rejects_a_channel_without_knowledge_files(self) -> None:
        with self.assertRaises(ValueError):
            _channel(knowledge_files=[])
