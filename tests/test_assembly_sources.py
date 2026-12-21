import unittest

from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.assembly.sources import web_pages
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.notes.config import NotesConfig

_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://rules.example/rules.txt"


class WebPagesTests(unittest.TestCase):
    def test_are_the_web_addresses_among_every_channel_s_sources_each_once(self) -> None:
        channels = [
            Channel(
                "alice", "https://www.twitch.tv/alice_tv", ["prompts/alice.md"], reference_files=[_ARCHIVE, "rules.md"]
            ),
            Channel("bob", "https://www.twitch.tv/bob_tv", ["prompts/bob.md", _RULES], reference_files=[_ARCHIVE]),
        ]
        tables = (JournalConfig("chat.md"), JournalConfig("speech.md"), NotesConfig("notes.md"), AnswerConfig("i.md"))
        self.assertEqual(web_pages(Config(channels, *tables)), [_ARCHIVE, _RULES])
