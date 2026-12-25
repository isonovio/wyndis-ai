import tempfile
import unittest
from pathlib import Path

from wyndis_ai.core.community import Channel, Community
from wyndis_ai.sources.reader import Sources
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.folder import State

_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "https://archive.example/rules.txt"


class SourcesTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = State(Path(temp.name))
        self.mirror = WebMirror(self.state.folder("web-mirror"))
        self.sources = Sources(self.state, self.mirror)
        self.write("prompts/alice.md", "CHANNEL NOTES\n")

    def write(self, path: str, text: str) -> None:
        file = self.state.file_of(path)
        file.parent.mkdir(exist_ok=True)
        file.write_text(text, "utf-8")

    def test_reads_a_path_from_the_state_and_a_web_address_from_its_copy_in_order(self) -> None:
        self.mirror.save(_ARCHIVE, "ARCHIVE\n")
        expected = {_ARCHIVE: "ARCHIVE", "prompts/alice.md": "CHANNEL NOTES"}
        self.assertEqual(self.sources.read([_ARCHIVE, "prompts/alice.md"]), expected)
        self.assertEqual(self.sources.texts(["prompts/alice.md", _ARCHIVE]), ["CHANNEL NOTES", "ARCHIVE"])

    def test_leaves_out_a_page_not_mirrored_yet_and_an_empty_file(self) -> None:
        self.write("prompts/empty.md", "\n")
        self.assertEqual(self.sources.texts([_RULES, "prompts/empty.md", "prompts/alice.md"]), ["CHANNEL NOTES"])

    def test_reads_a_refreshed_copy_and_an_edited_file_the_next_time(self) -> None:
        self.mirror.save(_ARCHIVE, "BEFORE")
        self.assertEqual(self.sources.texts(["prompts/alice.md", _ARCHIVE]), ["CHANNEL NOTES", "BEFORE"])
        self.mirror.save(_ARCHIVE, "AFTER")
        self.write("prompts/alice.md", "EDITED NOTES")
        self.assertEqual(self.sources.texts(["prompts/alice.md", _ARCHIVE]), ["EDITED NOTES", "AFTER"])

    def test_the_system_blocks_are_the_instructions_the_knowledge_and_which_channel_or_channels_these_are(self) -> None:
        self.write("prompts/instructions.md", "INSTRUCTIONS\n")
        alice, bob = Channel("alice", "https://www.twitch.tv/Alice_TV"), Channel("bob", "https://www.twitch.tv/bob_tv")
        community = Community("friends", [alice, bob], ["prompts/alice.md"], "Europe/Amsterdam")
        this_channel = "This is the channel twitch.tv/alice_tv. Its local time is Europe/Amsterdam."
        its_channels = "Channels: twitch.tv/alice_tv, twitch.tv/bob_tv. Local time: Europe/Amsterdam."
        of_channel = self.sources.system_blocks_of_channel("prompts/instructions.md", community, alice)
        of_community = self.sources.system_blocks_of_community("prompts/instructions.md", community)
        self.assertEqual(of_channel, ["INSTRUCTIONS", "CHANNEL NOTES", this_channel])
        self.assertEqual(of_community, ["INSTRUCTIONS", "CHANNEL NOTES", its_channels])

    def test_a_missing_file_is_an_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            self.sources.texts(["prompts/missing.md"])
