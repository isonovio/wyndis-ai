from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.journal import digest_writer
from wyndis_ai.assembly.sources import system_blocks_reader
from wyndis_ai.assembly.state import chat_segments
from wyndis_ai.chat.capture import ChatCapture
from wyndis_ai.chat.memory import ChatMemory
from wyndis_ai.chat.prompt import StatementExtractor
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.notes.store import Notes

_SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD = 15


def chat_capture(config: Config, community: Community, channel: Channel) -> ChatCapture:
    return ChatCapture(
        channel.url, chat_segments(config, community, channel), _SECONDS_BEFORE_RESTARTING_A_CHAT_DOWNLOAD
    )


def chat_memory(config: Config, community: Community, channel: Channel, notes: Notes, clients: Clients) -> ChatMemory:
    read_notes_prompt = system_blocks_reader(config, community, channel, config.notes.instructions_file)
    return ChatMemory(
        notes=notes,
        digest_writer=digest_writer(config, config.chat, community, channel, clients),
        claude_for_notes=clients.claude(config.notes.claude),
        statement_extractor=StatementExtractor(read_notes_prompt, community.zone_info),
    )
