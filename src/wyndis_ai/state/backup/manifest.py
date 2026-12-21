import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.state.files import write_in_one_rename

_LOG = logging.getLogger(__name__)


class FileState(msgspec.Struct, frozen=True):
    size: int
    modified_ns: int

    @classmethod
    def of(cls, file: Path) -> Self:
        status = file.stat()
        return cls(status.st_size, status.st_mtime_ns)


@dataclass(frozen=True)
class Manifest:
    file: Path
    synced: dict[str, FileState]

    @classmethod
    def load(cls, file: Path) -> Self:
        if not file.exists():
            return cls(file, {})
        try:
            return cls(file, msgspec.json.decode(file.read_bytes(), type=dict[str, FileState]))
        except msgspec.DecodeError as error:
            _LOG.warning("%s is unreadable, so every file will be uploaded again: %s", file.name, error)
            return cls(file, {})

    def has_been_saved(self) -> bool:
        return self.file.exists()

    def save(self) -> None:
        write_in_one_rename(self.file, msgspec.json.encode(self.synced))

    def unsynced(self, states: dict[str, FileState]) -> dict[str, FileState]:
        return {key: state for key, state in states.items() if self.synced.get(key) != state}

    def record(self, key: str, state: FileState) -> None:
        self.synced[key] = state

    def keep_only(self, keys: set[str]) -> None:
        for key in self.synced.keys() - keys:
            del self.synced[key]

    def forget(self, key: str) -> None:
        self.synced.pop(key, None)
