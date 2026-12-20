import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from wyndis_ai.client.claude import Claude
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.speech.entries import SpeechEntry, render_speech_block

_LOG = logging.getLogger(__name__)
_DIGEST_REQUEST = "Write the digest of the speech above."


@dataclass(frozen=True)
class SpeechMemory:
    segments: Segments[SpeechEntry]
    claude: Claude
    digest_composer: DigestComposer

    async def remember(self, segment: Segment[SpeechEntry]) -> None:
        """Files the segment's digest entry, then marks it as digested."""
        entries = segment.entries(datetime.now(UTC))
        self.segments.record_digest_of(segment, await self._digest(entries) if entries else "")

    async def _digest(self, entries: list[SpeechEntry]) -> str:
        composer = self.digest_composer
        request = f"{render_speech_block(entries, composer.timezone)}\n{_DIGEST_REQUEST}"
        response = await self.claude.send_message(
            system_blocks=composer.system_blocks, cached_user_blocks=[], uncached_user_block=request
        )
        if response.stop_reason != "end_turn":
            _LOG.warning("%s: a reply ended with %s", self.segments.root.name, response.stop_reason)
        return composer.compose_digest(entries, response.text)
