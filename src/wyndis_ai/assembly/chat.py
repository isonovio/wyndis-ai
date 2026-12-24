from wyndis_ai.assembly.sources import system_blocks_reader
from wyndis_ai.assembly.state import chat_segments
from wyndis_ai.assembly.stream import closing_rule
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.chat.prompt import StatementExtractor
from wyndis_ai.client.claude import Claude
from wyndis_ai.client.stream_watch import StreamWatch
from wyndis_ai.config import Config
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15


def chat_capture(config: Config, channel: Channel) -> ChatCapture:
    return ChatCapture(channel.url, chat_segments(config, channel), _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD)


def chat_consolidator(
    config: Config, channel: Channel, capture: ChatCapture, notes: Notes, stream_watch: StreamWatch
) -> Consolidator[ChatEntry]:
    return Consolidator(
        segments=capture.segments,
        closing_rule=closing_rule(config.chat, stream_watch),
        capture=capture,
        memory=_chat_memory(config, channel, notes),
        seconds_between_checks=config.chat.minutes_between_checks * 60,
    )


def _chat_memory(config: Config, channel: Channel, notes: Notes) -> ChatMemory:
    read_digest_prompt = system_blocks_reader(config, channel, config.chat.digest_instructions_file)
    read_notes_prompt = system_blocks_reader(config, channel, config.notes.instructions_file)
    return ChatMemory(
        notes=notes,
        claude_for_digests=Claude.from_environment(config.chat.claude),
        digest_composer=DigestComposer(read_digest_prompt, channel.zone_info),
        claude_for_notes=Claude.from_environment(config.notes.claude),
        statement_extractor=StatementExtractor(read_notes_prompt, channel.zone_info),
    )
