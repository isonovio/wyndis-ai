from datetime import timedelta

from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.sources import system_blocks_reader
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.closing import AfterStreamClosingRule
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.journal.consolidation import Capture, Consolidator, Memory
from wyndis_ai.journal.digest import DigestWriter
from wyndis_ai.journal.segments import Timestamped
from wyndis_ai.streams.community import CommunityStreams


def digest_writer(
    config: Config, journal: JournalConfig, community: Community, channel: Channel, clients: Clients
) -> DigestWriter:
    read_system_blocks = system_blocks_reader(config, community, channel, journal.digest_instructions_file)
    return DigestWriter(clients.claude(journal.claude), read_system_blocks, community.zone_info)


def consolidator[Entry: Timestamped](
    journal: JournalConfig, channel: Channel, capture: Capture[Entry], memory: Memory[Entry], streams: CommunityStreams
) -> Consolidator[Entry]:
    return Consolidator(
        closing_rule=AfterStreamClosingRule(timedelta(minutes=journal.quiet_minutes), channel, streams),
        capture=capture,
        memory=memory,
        seconds_between_checks=journal.minutes_between_checks * 60,
    )
