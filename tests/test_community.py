import unittest

import msgspec

from wyndis_ai.core.community import Community, is_web_address

_ARCHIVE = "https://archive.example/summary.txt"
_ALICE: dict[str, object] = {"name": "alice", "url": "https://www.twitch.tv/Alice_TV"}
_FRIENDS: dict[str, object] = {"name": "friends", "channels": [_ALICE], "knowledge_files": ["prompts/friends.md"]}


def _community(**fields: object) -> Community:
    return msgspec.convert(_FRIENDS | fields, type=Community)


class CommunityTests(unittest.TestCase):
    def test_a_web_address_is_one_that_starts_with_https(self) -> None:
        self.assertTrue(is_web_address(_ARCHIVE))
        self.assertFalse(is_web_address("prompts/friends.md"))

    def test_a_channel_knows_its_lower_case_twitch_login(self) -> None:
        self.assertEqual(_community().channels[0].twitch_login, "alice_tv")

    def test_rejects_a_source_that_is_empty_or_an_address_that_is_not_one_https_address(self) -> None:
        for source in ("http://archive.example/summary.txt", "https://a.example/a b", 'https://a.example/"x"', ""):
            for fields in ({"knowledge_files": ["prompts/friends.md", source]}, {"reference_files": [source]}):
                with self.subTest(fields=fields), self.assertRaises(ValueError):
                    _community(**fields)

    def test_rejects_an_unknown_timezone(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown timezone: Mars/Olympus"):
            _community(timezone="Mars/Olympus")

    def test_rejects_a_url_that_is_not_a_twitch_channel(self) -> None:
        for url in (
            "https://twitch.tv/alice_tv",
            "https://www.twitch.tv/alice_tv/videos",
            "https://www.youtube.com/@alice",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                _community(channels=[_ALICE | {"url": url}])

    def test_rejects_a_name_with_other_characters(self) -> None:
        for fields in ({"name": "../friends"}, {"channels": [_ALICE | {"name": "al ice"}]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                _community(**fields)

    def test_rejects_a_community_without_channels_or_knowledge_files(self) -> None:
        nothing: list[object] = []
        for fields in ({"channels": nothing}, {"knowledge_files": nothing}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                _community(**fields)
