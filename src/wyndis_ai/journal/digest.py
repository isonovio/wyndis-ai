from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import tzinfo

from wyndis_ai.journal.segments import Timestamped
from wyndis_ai.utils.redaction import remove_emails_and_long_numbers

_NOTHING_TO_KEEP = "NOTHING"


@dataclass(frozen=True)
class DigestComposer:
    instructions: str
    read_knowledge: Callable[[], list[str]]
    timezone: tzinfo

    @property
    def system_blocks(self) -> list[str]:
        return [self.instructions, *self.read_knowledge()]

    def compose_digest(self, entries: Sequence[Timestamped], model_reply: str) -> str:
        without_private_numbers = remove_emails_and_long_numbers(model_reply, self.system_blocks)
        summary = "\n".join(line.strip() for line in without_private_numbers.splitlines() if line.strip())
        if summary.strip(".").upper() in ("", _NOTHING_TO_KEEP):
            return ""
        return f"{self._render_period(entries)}\n{summary}\n"

    def _render_period(self, entries: Sequence[Timestamped]) -> str:
        start = entries[0].at.astimezone(self.timezone)
        end = entries[-1].at.astimezone(self.timezone)
        end_format = "%H:%M" if end.date() == start.date() else "%Y-%m-%d %H:%M"
        return f"{start:%Y-%m-%d %H:%M} to {end:{end_format}}"
