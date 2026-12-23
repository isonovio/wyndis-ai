import asyncio
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NoReturn, Protocol

from wyndis_ai.state.folder import State

_LOG = logging.getLogger(__name__)
_SECONDS_BETWEEN_PASSES = 24 * 60 * 60


class FileOwner(Protocol):
    def finished_files(self, moment: datetime) -> list[Path]:
        """The owner's files that were complete by the moment and that nothing reads any more."""
        ...


@dataclass(frozen=True)
class RetentionService:
    """Deletes what the owners of files in the state finished longer ago than the time to keep it."""

    state: State
    owners: Sequence[FileOwner]
    time_to_keep: timedelta

    async def keep_deleting(self) -> NoReturn:
        while True:
            self.delete_old_files(datetime.now(UTC))
            await asyncio.sleep(_SECONDS_BETWEEN_PASSES)

    def delete_old_files(self, now: datetime) -> None:
        with self.state.lock():
            for owner in self.owners:
                for file in owner.finished_files(now - self.time_to_keep):
                    self.state.delete(self.state.path_of(file))
                    _LOG.info("%s: deleted, its time to be kept is over", file)
