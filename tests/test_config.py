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
_FRIENDS = """
[[communities]]
name = "friends"
knowledge_files = ["prompts/shared.md", "prompts/friends.md"]

[[communities.channels]]
name = "alice"
url = "https://www.twitch.tv/Alice_TV"

[[communities.channels]]
name = "bob"
url = "https://www.twitch.tv/bob_tv"
"""
_OTHERS = """
[[communities]]
name = "others"
knowledge_files = ["prompts/others.md"]
channels = [{ name = "carol", url = "https://www.twitch.tv/carol_tv" }]
"""
_ONE_COMMUNITY = _LAYERS + _FRIENDS


class LoadConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name).resolve()
        (self.folder / "prompts").mkdir()
        for name in ("chat-digest", "speech-digest", "notes", "instructions", "shared", "friends", "others"):
            (self.folder / f"prompts/{name}.md").write_text(name, "utf-8")

    def load(self, text: str) -> Config:
        file = self.folder / "config.toml"
        file.write_text(text, "utf-8")
        return load_config(file)

    def test_the_state_is_the_folder_of_the_config_file(self) -> None:
        self.assertEqual(self.load(_ONE_COMMUNITY).state, State(self.folder))

    def test_rejects_a_configuration_that_names_a_file_the_state_lacks(self) -> None:
        (self.folder / "prompts/friends.md").unlink()
        with self.assertRaisesRegex(FileNotFoundError, "config.toml names files that .*: prompts/friends.md$"):
            self.load(_ONE_COMMUNITY)
        rules = 'reference_files = ["https://archive.example/rules.txt", "prompts/rules.md"]\n'
        with self.assertRaisesRegex(FileNotFoundError, ": prompts/friends.md, prompts/rules.md$"):
            self.load(_ONE_COMMUNITY + _OTHERS + rules)

    def test_rejects_a_configuration_that_names_a_file_outside_the_state(self) -> None:
        for path in ("../notes.md", str(self.folder / "prompts/notes.md")):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "not a path of a file in the state"):
                self.load(_ONE_COMMUNITY.replace("prompts/notes.md", path))

    def test_defaults(self) -> None:
        config = self.load(_ONE_COMMUNITY)
        self.assertEqual(config.chat, JournalConfig("prompts/chat-digest.md", 60, 5, _OPUS))
        self.assertEqual(config.speech, JournalConfig("prompts/speech-digest.md", 60, 5, _OPUS))
        self.assertEqual(config.notes, NotesConfig("prompts/notes.md", 10_000, _OPUS))
        self.assertEqual(config.answer, AnswerConfig("prompts/instructions.md", 100_000, 200, _SONNET))
        self.assertEqual(config.server, ServerConfig(8080))
        self.assertEqual(config.communities[0].timezone, "UTC")
        self.assertEqual(config.communities[0].reference_files, [])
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
        config = self.load(tables + _FRIENDS)
        haiku = ClaudeConfig("claude-haiku-5-5", "medium")
        self.assertEqual(config.chat, JournalConfig("prompts/chat-digest.md", 30, 2.5))
        self.assertEqual(config.speech, JournalConfig("prompts/speech-digest.md", 15, 10))
        self.assertEqual(config.notes, NotesConfig("prompts/notes.md", 2000))
        self.assertEqual(config.answer, AnswerConfig("prompts/instructions.md", 5000, 20, haiku))
        self.assertEqual(config.server, ServerConfig(9000))
        self.assertEqual(config.web_mirror, WebMirrorConfig(1440))

    def test_an_alerts_table_turns_the_alerts_on(self) -> None:
        self.assertEqual(self.load(_ONE_COMMUNITY + "[alerts]\n").alerts, AlertsConfig(60))
        config = self.load(_ONE_COMMUNITY + "[alerts]\nminutes_between_repeats = 0.5\n")
        self.assertEqual(config.alerts, AlertsConfig(0.5))

    def test_a_backup_table_turns_the_backup_on(self) -> None:
        self.assertEqual(self.load(_ONE_COMMUNITY + "[backup]\n").backup, BackupConfig(5))
        config = self.load(_ONE_COMMUNITY + "[backup]\nminutes_between_uploads = 0.5\n")
        self.assertEqual(config.backup, BackupConfig(0.5))

    def test_a_retention_table_turns_the_retention_on(self) -> None:
        self.assertEqual(self.load(_ONE_COMMUNITY + "[retention]\n").retention, RetentionConfig(30))
        self.assertEqual(self.load(_ONE_COMMUNITY + "[retention]\ndays = 7\n").retention, RetentionConfig(7))

    def test_finds_a_channel_and_its_community_by_the_name_of_the_channel(self) -> None:
        config = self.load(_ONE_COMMUNITY + _OTHERS)
        friends, others = config.communities
        self.assertEqual(config.channel("bob"), (friends, friends.channels[1]))
        self.assertEqual(config.channel("carol"), (others, others.channels[0]))
        with self.assertRaisesRegex(ValueError, "Unknown channel: friends"):
            config.channel("friends")

    def test_rejects_a_configuration_without_a_required_table(self) -> None:
        chat, speech, notes = (
            '[chat]\ndigest_instructions_file = "prompts/chat-digest.md"\n',
            '[speech]\ndigest_instructions_file = "prompts/speech-digest.md"\n',
            '[notes]\ninstructions_file = "prompts/notes.md"\n',
        )
        for table in (chat, speech, notes, "[answer]\n", _FRIENDS):
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.load(_ONE_COMMUNITY.replace(table, ""))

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
                self.load(_ONE_COMMUNITY.replace(table, f"{table}\n{setting}"))
        backup, web_mirror = "[backup]\nminutes_between_uploads = 0\n", "[web_mirror]\nminutes_between_refreshes = 0\n"
        server = ("[server]\nport = 0\n", "[server]\nport = 70000\n")
        alerts, retention = "[alerts]\nminutes_between_repeats = 0\n", "[retention]\ndays = 0\n"
        for table in (*server, backup, web_mirror, alerts, retention):
            with self.subTest(table=table), self.assertRaises(ValueError):
                self.load(table + _ONE_COMMUNITY)

    def test_a_claude_table_must_name_a_model_and_a_known_effort(self) -> None:
        for owner in ("chat", "speech", "notes", "answer"):
            for settings in ('effort = "low"', 'model = "claude-opus-5-6"\neffort = "extreme"'):
                with self.subTest(owner=owner, settings=settings), self.assertRaises(ValueError):
                    self.load(f"{_ONE_COMMUNITY}[{owner}.claude]\n{settings}\n")

    def test_rejects_names_and_urls_that_differ_only_by_case(self) -> None:
        for name, same, message in (
            ('"others"', '"Friends"', "Community names must be unique"),
            ('"carol"', '"Alice"', "Channel names must be unique"),
            ("carol_tv", "alice_tv", "Channel URLs must be unique"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                self.load(_ONE_COMMUNITY + _OTHERS.replace(name, same))
