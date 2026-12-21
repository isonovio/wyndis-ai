from pathlib import Path

from wyndis_ai.assembly.sources import knowledge_reader
from wyndis_ai.assembly.speech import closing_rule
from wyndis_ai.assembly.state import chat_segments, notes
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.chat.prompt import StatementExtractor
from wyndis_ai.client.claude import Claude
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.records.chat import ChatMessage
from wyndis_ai.speech.capture import SpeechCapture

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15


def chat_capture(config: Config, channel: Channel) -> ChatCapture:
    return ChatCapture(channel.url, chat_segments(config, channel), _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD)


def chat_consolidator(
    config: Config, channel: Channel, capture: ChatCapture, speech_capture: SpeechCapture, claude: Claude
) -> Consolidator[ChatMessage]:
    """The chat's consolidator, which closes a segment only while the channel's speech capture is not live."""
    return Consolidator(
        segments=capture.segments,
        closing_rule=closing_rule(config.chat, speech_capture),
        capture=capture,
        memory=_chat_memory(config, channel, claude),
        seconds_between_checks=config.chat.minutes_between_checks * 60,
    )


def _chat_memory(config: Config, channel: Channel, claude: Claude) -> ChatMemory:
    digest_instructions = Path(config.chat.digest_instructions_file).read_text("utf-8").strip()
    notes_instructions = Path(config.notes.instructions_file).read_text("utf-8").strip()
    read_knowledge = knowledge_reader(config, channel)
    return ChatMemory(
        notes=notes(config, channel),
        claude=claude,
        digest_composer=DigestComposer(digest_instructions, read_knowledge, channel.zone_info),
        statement_extractor=StatementExtractor(notes_instructions, read_knowledge, channel.zone_info),
    )
