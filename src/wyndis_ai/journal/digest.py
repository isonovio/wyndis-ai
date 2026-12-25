from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import tzinfo
from pathlib import Path

from wyndis_ai.client.claude import Claude
from wyndis_ai.journal.request import ask_about_segment
from wyndis_ai.journal.segments import Timestamped
from wyndis_ai.utils.redaction import remove_emails_and_long_numbers

_NOTHING_TO_KEEP = "NOTHING"


@dataclass(frozen=True)
class DigestWriter:
    claude: Claude
    read_system_blocks: Callable[[], list[str]]
    timezone: tzinfo

    async def write_digest(self, segment_file: Path, entries: Sequence[Timestamped], request: str) -> str:
        """The segment's digest entry, empty when nothing is worth keeping; `request` shows Claude the entries."""
        system_blocks = self.read_system_blocks()
        reply = await ask_about_segment(self.claude, segment_file, system_blocks, request)
        without_private_numbers = remove_emails_and_long_numbers(reply, system_blocks)
        summary = "\n".join(line.strip() for line in without_private_numbers.splitlines() if line.strip())
        if summary.strip(".").upper() in ("", _NOTHING_TO_KEEP):
            return ""
        return f"{self._render_period(entries)}\n{summary}\n"

    def _render_period(self, entries: Sequence[Timestamped]) -> str:
        start = entries[0].at.astimezone(self.timezone)
        end = entries[-1].at.astimezone(self.timezone)
        end_format = "%H:%M" if end.date() == start.date() else "%Y-%m-%d %H:%M"
        return f"{start:%Y-%m-%d %H:%M} to {end:{end_format}}"
