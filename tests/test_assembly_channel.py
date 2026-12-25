import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch

from config_samples import CONFIG, write_config
from wyndis_ai.assembly.channel import ChannelService, channel_service
from wyndis_ai.assembly.state import notes
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.client.claude import ClaudeConfig
from wyndis_ai.client.nightbot import Nightbot
from wyndis_ai.client.transcription import Transcriber
from wyndis_ai.client.twitch import Twitch
from wyndis_ai.config import load_config
from wyndis_ai.speech.memory import SpeechMemory

_CLAUDE_TABLES = """
[chat.claude]
model = "for-chat"

[speech.claude]
model = "for-speech"
effort = "medium"

[notes.claude]
model = "for-notes"
effort = "high"

[answer.claude]
model = "for-answers"
effort = "max"
"""


class ChannelServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state_root = Path(temp.name)

    def service_of(self, config_text: str) -> ChannelService:
        config = load_config(write_config(self.state_root, config_text))
        community, channel = config.channel("alice")
        transcriber, nightbot = cast(Transcriber, SimpleNamespace()), cast(Nightbot, SimpleNamespace())
        with patch.dict("os.environ", {"HOME": str(self.state_root)}, clear=True):
            return channel_service(
                config,
                community,
                channel,
                notes(config, community),
                transcriber,
                nightbot,
                cast(Twitch, SimpleNamespace()),
            )

    def test_each_service_asks_claude_with_the_settings_of_its_own_table(self) -> None:
        service = self.service_of(CONFIG + _CLAUDE_TABLES)
        chat_memory, speech_memory = service.chat_consolidator.memory, service.speech_consolidator.memory
        assert isinstance(chat_memory, ChatMemory)
        assert isinstance(speech_memory, SpeechMemory)
        self.assertEqual(chat_memory.claude_for_digests.config, ClaudeConfig("for-chat", "low"))
        self.assertEqual(chat_memory.claude_for_notes.config, ClaudeConfig("for-notes", "high"))
        self.assertEqual(speech_memory.claude.config, ClaudeConfig("for-speech", "medium"))
        self.assertEqual(service.answer_service.claude.config, ClaudeConfig("for-answers", "max"))

    def test_the_cache_is_kept_for_the_model_that_answers(self) -> None:
        service = self.service_of(CONFIG)
        self.assertEqual(service.cache_keeper.claude.config, service.answer_service.claude.config)
