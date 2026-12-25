import unittest

from wyndis_ai.assembly.sources import web_pages
from wyndis_ai.core.community import Channel, Community

_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://rules.example/rules.txt"


class WebPagesTests(unittest.TestCase):
    def test_are_the_web_addresses_among_the_communities_sources_each_once(self) -> None:
        channels = [Channel("alice", "https://www.twitch.tv/alice_tv")]
        communities = [
            Community("friends", channels, ["friends.md"], reference_files=[_ARCHIVE, "rules.md"]),
            Community("others", channels, ["others.md", _RULES], reference_files=[_ARCHIVE]),
        ]
        self.assertEqual(web_pages(communities), [_ARCHIVE, _RULES])
