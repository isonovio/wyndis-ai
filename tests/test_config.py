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
from wyndis_ai.state.folder import State
from wyndis_ai.state.retention.config import RetentionConfig

_OPUS = ClaudeConfig("claude-opus-5-6", "low")
_SONNET = ClaudeConfig("claude-sonnet-5-6", "low")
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
        (self.folder / "prompts").mkdir()
        for name in ("chat-digest", "speech-digest", "notes", "instructions", "shared", "alice", "bob"):
            (self.folder / f"prompts/{name}.md").write_text(name, "utf-8")

    def load(self, text: str) -> Config:
        file = self.folder / "config.toml"
        file.write_text(text, "utf-8")
        return load_config(file)

    def test_the_state_is_the_folder_of_the_config_file(self) -> None:
        self.assertEqual(self.load(_ONE_CHANNEL).state, State(self.folder))

    def test_rejects_a_configuration_that_names_a_file_the_state_lacks(self) -> None:
        (self.folder / "prompts/alice.md").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "config.toml names files that .*: prompts/alice.md$"):
            self.load(_ONE_CHANNEL)
        rules = 'reference_files = ["https://archive.example/rules.txt", "prompts/rules.md"]\n'
        with self.assertRaisesRegex(FileNotFoundError, ": prompts/alice.md, prompts/rules.md$"):
            self.load(_ONE_CHANNEL + rules)

    def test_rejects_a_configuration_that_names_a_file_outside_the_state(self) -> None:
        for path in ("../notes.md", str(self.folder / "prompts/notes.md")):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "not a path of a file in the state"):
                self.load(_ONE_CHANNEL.replace("prompts/notes.md", path))

    def test_defaults(self) -> None:
        config = self.load(_ONE_CHANNEL)
        self.assertEqual(config.chat, JournalConfig("prompts/chat-digest.md", 60, 5, _OPUS))
        self.assertEqual(config.speech, JournalConfig("prompts/speech-digest.md", 60, 5, _OPUS))
        self.assertEqual(config.notes, NotesConfig("prompts/notes.md", 10_000, _OPUS))
        self.assertEqual(config.answer, AnswerConfig("prompts/instructions.md", 100_000, 200, _SONNET))
        self.assertEqual(config.server, ServerConfig(8080))
        self.assertEqual(config.channels[0].timezone, "UTC")
        self.assertEqual(config.channels[0].reference_files, [])
        self.assertEqual(config.web_mirror, WebMirrorConfig(60))
        self.assertIsNone(config.backup)
        self.assertIsNone(config.retention)
        self.assertIsNone(config.alerts)

    def test_reads_every_layer_table(self) -> None:
        tables = """
[chat]
digest_instructions_file = "prompts/chat-digest.md"
minutes_between_checks = 30
quiet_minutes = 2.5

[speech]
digest_instructions_file = "prompts/speech-digest.md"
minutes_between_checks = 15
quiet_minutes = 10

[notes]
instructions_file = "prompts/notes.md"
max_community_characters = 2000

[answer]
instructions_file = "prompts/instructions.md"
max_digest_characters = 5000
max_answers_per_day = 20

[answer.claude]
model = "claude-haiku-5-5"
effort = "medium"

[server]
port = 9000

[web_mirror]
minutes_between_refreshes = 1440
"""
        config = self.load(tables + _ALICE)
        haiku = ClaudeConfig("claude-haiku-5-5", "medium")
        self.assertEqual(config.chat, JournalConfig("prompts/chat-digest.md", 30, 2.5))
        self.assertEqual(config.speech, JournalConfig("prompts/speech-digest.md", 15, 10))
        self.assertEqual(config.notes, NotesConfig("prompts/notes.md", 2000))
        self.assertEqual(config.answer, AnswerConfig("prompts/instructions.md", 5000, 20, haiku))
        self.assertEqual(config.server, ServerConfig(9000))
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
            ("[notes]", "max_community_characters = 0"),
            ("[answer]", "max_digest_characters = 0"),
            ("[answer]", "max_answers_per_day = -1"),
        ):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                self.load(_ONE_CHANNEL.replace(table, f"{table}\n{setting}"))
        backup, web_mirror = "[backup]\nminutes_between_uploads = 0\n", "[web_mirror]\nminutes_between_refreshes = 0\n"
        server = ("[server]\nport = 0\n", "[server]\nport = 70000\n")
        alerts, retention = "[alerts]\nminutes_between_repeats = 0\n", "[retention]\ndays = 0\n"
        for table in (*server, backup, web_mirror, alerts, retention):
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.load(table + _ONE_CHANNEL)

    def test_a_claude_table_must_name_a_model_and_a_known_effort(self) -> None:
        for owner in ("chat", "speech", "notes", "answer"):
            for settings in ('effort = "low"', 'model = "claude-opus-5-6"\neffort = "extreme"'):
                with self.subTest(owner=owner, settings=settings), self.assertRaises(ValueError):
                    self.load(f"{_ONE_CHANNEL}[{owner}.claude]\n{settings}\n")

    def test_channels_may_share_notes_when_their_timezones_are_the_same(self) -> None:
        alice, bob = f'{_ALICE}notes = "twins"\n', f'{_BOB}notes = "twins"\n'
        config = self.load(_LAYERS + alice + bob)
        self.assertEqual([channel.notes_name for channel in config.channels], ["twins", "twins"])
        with self.assertRaisesRegex(ValueError, "Channels that share notes must have the same timezone: twins"):
            self.load(f'{_LAYERS}{alice}{bob}timezone = "Europe/Amsterdam"\n')

    def test_rejects_channel_names_that_differ_only_by_case(self) -> None:
        with self.assertRaisesRegex(ValueError, "Channel names must be unique"):
            self.load(_ONE_CHANNEL + _BOB.replace('"bob"', '"Alice"'))

    def test_rejects_channel_urls_that_differ_only_by_case(self) -> None:
        with self.assertRaisesRegex(ValueError, "Channel URLs must be unique"):
            self.load(_ONE_CHANNEL + _BOB.replace("bob_tv", "alice_tv"))
