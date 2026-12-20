import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.backup.files import FileState
from wyndis_ai.partial_files import write_in_one_rename

_LOG = logging.getLogger(__name__)


class SyncedFile(msgspec.Struct, frozen=True):
    state: FileState
    etag: str | None


@dataclass(frozen=True)
class Manifest:
    file: Path
    synced: dict[str, SyncedFile]

    @classmethod
    def load(cls, file: Path) -> Self:
        if not file.exists():
            return cls(file, {})
        try:
            return cls(file, msgspec.json.decode(file.read_bytes(), type=dict[str, SyncedFile]))
        except msgspec.DecodeError as error:
            _LOG.warning("%s is unreadable, so every file will be uploaded again: %s", file.name, error)
            return cls(file, {})

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        write_in_one_rename(self.file, msgspec.json.encode(self.synced))

    def unsynced(self, states: dict[str, FileState]) -> dict[str, FileState]:
        return {key: state for key, state in states.items() if self._state_synced_for(key) != state}

    def record(self, key: str, state: FileState, etag: str | None) -> None:
        self.synced[key] = SyncedFile(state, etag)

    def keep_only(self, keys: set[str]) -> None:
        for key in self.synced.keys() - keys:
            del self.synced[key]

    def _state_synced_for(self, key: str) -> FileState | None:
        synced = self.synced.get(key)
        return synced.state if synced else None
