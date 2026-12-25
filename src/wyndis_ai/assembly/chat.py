from datetime import timedelta

from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.sources import system_blocks_reader
from wyndis_ai.assembly.state import chat_segments
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.chat.prompt import StatementExtractor
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.closing import AfterStreamClosingRule
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.streams.community import CommunityStreams

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15


def chat_capture(config: Config, community: Community, channel: Channel) -> ChatCapture:
    return ChatCapture(
        channel.url, chat_segments(config, community, channel), _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD
    )


def chat_consolidator(
    config: Config,
    community: Community,
    channel: Channel,
    capture: ChatCapture,
    notes: Notes,
    streams: CommunityStreams,
    clients: Clients,
) -> Consolidator[ChatEntry]:
    return Consolidator(
        segments=capture.segments,
        closing_rule=AfterStreamClosingRule(timedelta(minutes=config.chat.quiet_minutes), channel, streams),
        capture=capture,
        memory=_chat_memory(config, community, channel, notes, clients),
        seconds_between_checks=config.chat.minutes_between_checks * 60,
    )


def _chat_memory(config: Config, community: Community, channel: Channel, notes: Notes, clients: Clients) -> ChatMemory:
    read_digest_prompt = system_blocks_reader(config, community, channel, config.chat.digest_instructions_file)
    read_notes_prompt = system_blocks_reader(config, community, channel, config.notes.instructions_file)
    return ChatMemory(
        notes=notes,
        claude_for_digests=clients.claude(config.chat.claude),
        digest_composer=DigestComposer(read_digest_prompt, community.zone_info),
        claude_for_notes=clients.claude(config.notes.claude),
        statement_extractor=StatementExtractor(read_notes_prompt, community.zone_info),
    )
