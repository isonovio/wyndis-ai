import unittest

from wyndis_ai.assembly.sources import web_pages
from wyndis_ai.core.channel import Channel

_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://rules.example/rules.txt"


class WebPagesTests(unittest.TestCase):
    def test_are_the_web_addresses_among_the_channels_sources_each_once(self) -> None:
        channels = [
            Channel(
                "alice", "https://www.twitch.tv/alice_tv", ["prompts/alice.md"], reference_files=[_ARCHIVE, "rules.md"]
            ),
            Channel("bob", "https://www.twitch.tv/bob_tv", ["prompts/bob.md", _RULES], reference_files=[_ARCHIVE]),
        ]
        self.assertEqual(web_pages(channels), [_ARCHIVE, _RULES])
