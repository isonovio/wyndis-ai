import tempfile
import unittest
from pathlib import Path

from wyndis_ai.alerts.config import AlertsConfig
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.config import Config, load_config
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.notes.config import NotesConfig
from wyndis_ai.server.http import ServerConfig
from wyndis_ai.sources.config import WebMirrorConfig
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.retention.config import RetentionConfig

_LAYERS = """
[chat]
digest_instructions_file = "prompts/chat-digest.md"

[speech]
digest_instructions_file = "prompts/speech-digest.md"

[notes]
instructions_file = "prompts/notes.md"

[answer]
instructions_file = "prompts/instructions.md"
"""
_ALICE = """
[[channels]]
name = "alice"
url = "https://www.twitch.tv/Alice_TV"
knowledge_files = ["prompts/shared.md", "prompts/alice.md"]
"""
_BOB = """
[[channels]]
name = "bob"
url = "https://www.twitch.tv/bob_tv"
knowledge_files = ["prompts/bob.md"]
"""
_ONE_CHANNEL = _LAYERS + _ALICE


class LoadConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()

    def load(self, text: str) -> Config:
        file = self.folder / "config.toml"
        file.write_text(text, "utf-8")
        return load_config(file)

    def test_paths_are_resolved_against_the_folder_of_the_config_file(self) -> None:
        config = self.load('data_dir = "data"\n' + _ONE_CHANNEL)
        self.assertEqual(config.data_dir, str(self.folder / "data"))
        self.assertEqual(config.chat.digest_instructions_file, str(self.folder / "prompts/chat-digest.md"))
        self.assertEqual(config.speech.digest_instructions_file, str(self.folder / "prompts/speech-digest.md"))
        self.assertEqual(config.notes.instructions_file, str(self.folder / "prompts/notes.md"))
        self.assertEqual(config.answer.instructions_file, str(self.folder / "prompts/instructions.md"))
        expected = [str(self.folder / "prompts/shared.md"), str(self.folder / "prompts/alice.md")]
        self.assertEqual(config.channels[0].knowledge_files, expected)

    def test_defaults(self) -> None:
        config = self.load(_ONE_CHANNEL)
        self.assertEqual(config.data_dir, str(self.folder))
        self.assertEqual(config.chat, JournalConfig(str(self.folder / "prompts/chat-digest.md"), 60, 5))
        self.assertEqual(config.speech, JournalConfig(str(self.folder / "prompts/speech-digest.md"), 60, 5))
        self.assertEqual(config.answer, AnswerConfig(str(self.folder / "prompts/instructions.md"), 100_000, 200))
        self.assertEqual(config.server, ServerConfig(8080))
        self.assertEqual(config.claude, ClaudeConfig("claude-opus-5-5", "low"))
        self.assertEqual(config.channels[0].timezone, "UTC")
        self.assertEqual(config.channels[0].reference_files, [])
        self.assertEqual(config.web_mirror, WebMirrorConfig(60))
        self.assertIsNone(config.backup)
        self.assertIsNone(config.retention)
        self.assertIsNone(config.alerts)

    def test_reads_every_layer_table(self) -> None:
        tables = """
[chat]
digest_instructions_file = "chat-digest.md"
minutes_between_checks = 30
quiet_minutes = 2.5

[speech]
digest_instructions_file = "speech-digest.md"
minutes_between_checks = 15
quiet_minutes = 10

[notes]
instructions_file = "notes.md"

[answer]
instructions_file = "instructions.md"
max_digest_characters = 5000
max_answers_per_day = 20

[server]
port = 9000

[claude]
model = "claude-haiku-5-5"
effort = "medium"

[web_mirror]
minutes_between_refreshes = 1440
"""
        config = self.load(tables + _ALICE)
        self.assertEqual(config.chat, JournalConfig(str(self.folder / "chat-digest.md"), 30, 2.5))
        self.assertEqual(config.speech, JournalConfig(str(self.folder / "speech-digest.md"), 15, 10))
        self.assertEqual(config.notes, NotesConfig(str(self.folder / "notes.md")))
        self.assertEqual(config.answer, AnswerConfig(str(self.folder / "instructions.md"), 5000, 20))
        self.assertEqual(config.server, ServerConfig(9000))
        self.assertEqual(config.claude, ClaudeConfig("claude-haiku-5-5", "medium"))
        self.assertEqual(config.web_mirror, WebMirrorConfig(1440))

    def test_an_alerts_table_turns_the_alerts_on(self) -> None:
        self.assertEqual(self.load(_ONE_CHANNEL + "[alerts]\n").alerts, AlertsConfig(60))
        config = self.load(_ONE_CHANNEL + "[alerts]\nminutes_between_repeats = 0.5\n")
        self.assertEqual(config.alerts, AlertsConfig(0.5))

    def test_a_backup_table_turns_the_backup_on(self) -> None:
        self.assertEqual(self.load(_ONE_CHANNEL + "[backup]\n").backup, BackupConfig(5))
        config = self.load(_ONE_CHANNEL + "[backup]\nminutes_between_uploads = 0.5\n")
        self.assertEqual(config.backup, BackupConfig(0.5))

    def test_a_retention_table_turns_the_retention_on(self) -> None:
        self.assertEqual(self.load(_ONE_CHANNEL + "[retention]\n").retention, RetentionConfig(30))
        self.assertEqual(self.load(_ONE_CHANNEL + "[retention]\ndays = 7\n").retention, RetentionConfig(7))

    def test_channel_finds_by_name(self) -> None:
        config = self.load(_ONE_CHANNEL)
        self.assertIs(config.channel("alice"), config.channels[0])
        with self.assertRaisesRegex(ValueError, "Unknown channel: bob"):
            config.channel("bob")

    def test_rejects_a_configuration_without_a_required_table(self) -> None:
        chat, speech, notes = (
            '[chat]\ndigest_instructions_file = "prompts/chat-digest.md"\n',
            '[speech]\ndigest_instructions_file = "prompts/speech-digest.md"\n',
            '[notes]\ninstructions_file = "prompts/notes.md"\n',
        )
        for table in (chat, speech, notes, "[answer]\n", _ALICE):
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.load(_ONE_CHANNEL.replace(table, ""))

    def test_rejects_settings_out_of_range(self) -> None:
        for table, setting in (
            ("[chat]", "minutes_between_checks = 0"),
            ("[chat]", "quiet_minutes = -1"),
            ("[speech]", "minutes_between_checks = 0"),
            ("[speech]", "quiet_minutes = -1"),
            ("[answer]", "max_digest_characters = 0"),
            ("[answer]", "max_answers_per_day = -1"),
        ):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                self.load(_ONE_CHANNEL.replace(table, f"{table}\n{setting}"))
        backup, web_mirror = "[backup]\nminutes_between_uploads = 0\n", "[web_mirror]\nminutes_between_refreshes = 0\n"
        server_and_claude = ("[server]\nport = 0\n", "[server]\nport = 70000\n", '[claude]\neffort = "extreme"\n')
        alerts, retention = "[alerts]\nminutes_between_repeats = 0\n", "[retention]\ndays = 0\n"
        for table in (*server_and_claude, backup, web_mirror, alerts, retention):
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.load(table + _ONE_CHANNEL)

    def test_rejects_channel_names_that_differ_only_by_case(self) -> None:
        with self.assertRaisesRegex(ValueError, "Channel names must be unique"):
            self.load(_ONE_CHANNEL + _BOB.replace('"bob"', '"Alice"'))

    def test_rejects_channel_urls_that_differ_only_by_case(self) -> None:
        with self.assertRaisesRegex(ValueError, "Channel URLs must be unique"):
            self.load(_ONE_CHANNEL + _BOB.replace("bob_tv", "alice_tv"))

    def test_the_files_named_by_the_repository_config_exist(self) -> None:
        config = load_config(Path(__file__).parent.parent / "config.toml")
        knowledge_files = [file for channel in config.channels for file in channel.knowledge_files]
        instructions = [
            config.chat.digest_instructions_file,
            config.speech.digest_instructions_file,
            config.notes.instructions_file,
            config.answer.instructions_file,
        ]
        files = [*instructions, *knowledge_files]
        self.assertEqual([file for file in files if not Path(file).is_file()], [])
