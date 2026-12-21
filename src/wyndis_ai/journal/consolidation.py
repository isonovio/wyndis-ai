import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import NoReturn, Protocol

from wyndis_ai.client.claude import ClaudeError
from wyndis_ai.journal.segments import Segment, Segments, Timestamped
from wyndis_ai.memory_lock import MemoryLock

_LOG = logging.getLogger(__name__)


class ClosingRule[Entry: Timestamped](Protocol):
    async def allows_closing(self, entries: Sequence[Entry], now: datetime, /) -> bool:
        """Whether the newest segment may be closed now; `entries` are its own, and there is at least one."""
        ...


class Capture(Protocol):
    async def switch_to_new_segment(self) -> None: ...


class Memory[Entry: Timestamped](Protocol):
    async def remember(self, segment: Segment[Entry]) -> None:
        """Files what is worth keeping of a closed segment and marks it as digested; a Claude failure is raised."""
        ...


@dataclass(frozen=True)
class Consolidator[Entry: Timestamped]:
    segments: Segments[Entry]
    closing_rule: ClosingRule[Entry]
    capture: Capture
    memory: Memory[Entry]
    memory_lock: MemoryLock
    seconds_between_checks: float

    async def keep_consolidating(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.seconds_between_checks)
            await self.consolidate_once()

    async def consolidate_once(self) -> None:
        if await self._newest_segment_can_be_closed():
            await self.capture.switch_to_new_segment()
        await self._remember_closed_segments_in_order()

    async def _newest_segment_can_be_closed(self) -> bool:
        now = datetime.now(UTC)
        newest = self.segments.before(now)[-1:]
        entries = [entry for segment in newest for entry in segment.entries(now)]
        return bool(entries) and await self.closing_rule.allows_closing(entries, now)

    async def _remember_closed_segments_in_order(self) -> None:
        for segment in self.segments.closed_segments_awaiting_digest(datetime.now(UTC)):
            try:
                async with self.memory_lock.held():
                    await self.memory.remember(segment)
            except ClaudeError as error:
                _LOG.warning("%s: not digested yet and will be retried: %s", segment.file.name, error)
                return
