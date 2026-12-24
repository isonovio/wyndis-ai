import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from wyndis_ai.client.claude import Claude, ClaudeError
from wyndis_ai.journal.consolidation import NotRememberedYet
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segment
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.prompt import digest_request

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class SpeechMemory:
    claude: Claude
    digest_composer: DigestComposer

    async def remember(self, segment: Segment[SpeechEntry]) -> str:
        """Returns the segment's digest entry; a Claude failure raises `NotRememberedYet`."""
        entries = segment.entries(datetime.now(UTC))
        return await self._digest(segment.file, entries) if entries else ""

    async def _digest(self, segment_file: Path, entries: list[SpeechEntry]) -> str:
        composer = self.digest_composer
        request = digest_request(entries, composer.timezone)
        try:
            response = await self.claude.send_message(
                system_blocks=composer.read_system_blocks(), cached_user_blocks=[], uncached_user_block=request
            )
        except ClaudeError as error:
            raise NotRememberedYet(str(error)) from error
        if response.stop_reason != "end_turn":
            _LOG.warning("%s: a reply ended with %s", segment_file, response.stop_reason)
        return composer.compose_digest(entries, response.text)
