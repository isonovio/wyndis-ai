import tempfile
import unittest
from pathlib import Path

from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.config import Config, load_config

_ONE_CHANNEL = """
instructions_file = "prompts/instructions.md"

[consolidation]
instructions_file = "prompts/digest.md"

[[channels]]
name = "alice"
url = "https://www.twitch.tv/Alice_TV"
knowledge_files = ["prompts/shared.md", "prompts/alice.md"]
"""
_OTHER_CHANNEL = """
[[channels]]
name = "bob"
url = "https://www.twitch.tv/bob_tv"
knowledge_files = ["prompts/bob.md"]
"""


class LoadConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def load(self, text: str) -> Config:
        path = self.folder / "config.toml"
        path.write_text(text, "utf-8")
        return load_config(path)

    def test_paths_are_resolved_against_the_folder_of_the_config_file(self) -> None:
        config = self.load('data_dir = "data"\n' + _ONE_CHANNEL)
        self.assertEqual(config.data_dir, str(self.folder / "data"))
        self.assertEqual(config.instructions_file, str(self.folder / "prompts/instructions.md"))
        self.assertEqual(config.consolidation.instructions_file, str(self.folder / "prompts/digest.md"))
        expected = [str(self.folder / "prompts/shared.md"), str(self.folder / "prompts/alice.md")]
        self.assertEqual(config.channels[0].knowledge_files, expected)

    def test_defaults(self) -> None:
        config = self.load(_ONE_CHANNEL)
        self.assertEqual(config.data_dir, str(self.folder))
        self.assertEqual(config.max_digest_characters, 100_000)
        self.assertEqual((config.max_answers_per_day, config.port), (200, 8080))
        consolidation = config.consolidation
        self.assertEqual((consolidation.minutes_between_checks, consolidation.quiet_minutes), (60, 5))
        self.assertEqual(config.channels[0].timezone, "UTC")
        self.assertEqual(config.claude, ClaudeConfig("claude-opus-5-5", "low"))

    def test_channel_finds_by_name(self) -> None:
        config = self.load(_ONE_CHANNEL)
        self.assertIs(config.channel("alice"), config.channels[0])
        with self.assertRaisesRegex(ValueError, "Unknown channel: bob"):
            config.channel("bob")

    def test_rejects_an_unknown_timezone(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown timezone: Mars/Olympus"):
            self.load(_ONE_CHANNEL + 'timezone = "Mars/Olympus"\n')

    def test_rejects_channel_names_that_differ_only_by_case(self) -> None:
        duplicate = _OTHER_CHANNEL.replace('"bob"', '"Alice"')
        with self.assertRaisesRegex(ValueError, "Channel names must be unique"):
            self.load(_ONE_CHANNEL + duplicate)

    def test_rejects_channel_urls_that_differ_only_by_case(self) -> None:
        with self.assertRaisesRegex(ValueError, "Channel URLs must be unique"):
            self.load(_ONE_CHANNEL + _OTHER_CHANNEL.replace("bob_tv", "alice_tv"))

    def test_rejects_a_url_that_is_not_a_twitch_channel(self) -> None:
        for url in (
            "https://twitch.tv/alice_tv",
            "https://www.twitch.tv/alice_tv/videos",
            "https://www.youtube.com/@alice",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.load(_ONE_CHANNEL.replace("https://www.twitch.tv/Alice_TV", url))

    def test_finds_a_channel_by_its_twitch_login_whatever_the_case(self) -> None:
        config = self.load(_ONE_CHANNEL + _OTHER_CHANNEL)
        self.assertEqual(config.channels[0].twitch_login, "alice_tv")
        self.assertIs(config.channel_with_twitch_login("ALICE_tv"), config.channels[0])
        self.assertIs(config.channel_with_twitch_login("bob_tv"), config.channels[1])
        self.assertIsNone(config.channel_with_twitch_login("alice"))

    def test_rejects_a_channel_name_with_other_characters(self) -> None:
        with self.assertRaises(ValueError):
            self.load(_ONE_CHANNEL.replace('"alice"', '"al ice"'))

    def test_rejects_a_configuration_without_channels(self) -> None:
        with self.assertRaises(ValueError):
            self.load('instructions_file = "prompts/instructions.md"\nchannels = []\n')

    def test_rejects_a_channel_without_knowledge_files(self) -> None:
        with self.assertRaises(ValueError):
            self.load(_ONE_CHANNEL.replace('["prompts/shared.md", "prompts/alice.md"]', "[]"))

    def test_data_folders_are_under_the_data_dir(self) -> None:
        config = self.load('data_dir = "data"\n' + _ONE_CHANNEL)
        self.assertEqual(config.chat_folder(config.channels[0]), self.folder / "data/chat/alice")
        self.assertEqual(config.answers_folder, self.folder / "data/answers")

    def test_rejects_a_configuration_without_the_consolidation_table(self) -> None:
        with self.assertRaises(ValueError):
            self.load(_ONE_CHANNEL.replace('[consolidation]\ninstructions_file = "prompts/digest.md"\n', ""))

    def test_rejects_consolidation_intervals_that_are_not_positive(self) -> None:
        for setting in ("minutes_between_checks = 0", "quiet_minutes = -1"):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                self.load(_ONE_CHANNEL.replace("[[channels]]", f"{setting}\n\n[[channels]]"))

    def test_reads_the_claude_table(self) -> None:
        config = self.load(_ONE_CHANNEL + '\n[claude]\nmodel = "claude-haiku-5-5"\neffort = "medium"\n')
        self.assertEqual(config.claude, ClaudeConfig("claude-haiku-5-5", "medium"))

    def test_rejects_an_unknown_effort(self) -> None:
        with self.assertRaises(ValueError):
            self.load(_ONE_CHANNEL + '\n[claude]\neffort = "extreme"\n')

    def test_the_files_named_by_the_repository_config_exist(self) -> None:
        config = load_config(Path(__file__).parent.parent / "config.toml")
        knowledge_files = [file for channel in config.channels for file in channel.knowledge_files]
        files = [config.instructions_file, config.consolidation.instructions_file, *knowledge_files]
        self.assertEqual([file for file in files if not Path(file).is_file()], [])
