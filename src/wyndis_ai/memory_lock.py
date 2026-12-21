import asyncio
import fcntl
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

_SECONDS_BETWEEN_TRIES = 0.1


@dataclass(frozen=True)
class MemoryLock:
    """Held while digests and notes are filed, uploaded or imported, across the processes on one disk."""

    file: Path

    @asynccontextmanager
    async def held(self) -> AsyncGenerator[None]:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open("a") as handle:
            while not _try_to_lock(handle.fileno()):
                await asyncio.sleep(_SECONDS_BETWEEN_TRIES)
            yield


def _try_to_lock(descriptor: int) -> bool:
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True
