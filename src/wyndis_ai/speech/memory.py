from dataclasses import dataclass
from datetime import UTC, datetime

from wyndis_ai.journal.digest import DigestWriter
from wyndis_ai.journal.segments import Segment
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.prompt import digest_request


@dataclass(frozen=True)
class SpeechMemory:
    digest_writer: DigestWriter

    async def remember(self, segment: Segment[SpeechEntry]) -> str:
        """Returns the segment's digest entry; a Claude failure raises `NotRememberedYet`."""
        entries = segment.entries(datetime.now(UTC))
        if not entries:
            return ""
        request = digest_request(entries, self.digest_writer.timezone)
        return await self.digest_writer.write_digest(segment.file, entries, request)
