import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.state.files import write_in_one_rename

_LOG = logging.getLogger(__name__)


class FileStamp(msgspec.Struct, frozen=True):
    size: int
    modified_ns: int

    @classmethod
    def of(cls, file: Path) -> Self:
        status = file.stat()
        return cls(status.st_size, status.st_mtime_ns)


@dataclass(frozen=True)
class Manifest:
    """The stamp each file of a state had when it was last uploaded or restored, saved at `location`."""

    location: Path
    stamps: dict[str, FileStamp]

    @classmethod
    def load(cls, location: Path) -> Self:
        if not location.exists():
            return cls(location, {})
        try:
            return cls(location, msgspec.json.decode(location.read_bytes(), type=dict[str, FileStamp]))
        except msgspec.DecodeError as error:
            _LOG.warning("%s is unreadable, so every file will be uploaded again: %s", location.name, error)
            return cls(location, {})

    def has_been_saved(self) -> bool:
        return self.location.exists()

    def save(self) -> None:
        write_in_one_rename(self.location, msgspec.json.encode(self.stamps))

    def unsynced(self, stamps: dict[str, FileStamp]) -> dict[str, FileStamp]:
        return {path: stamp for path, stamp in stamps.items() if self.stamps.get(path) != stamp}

    def record(self, path: str, stamp: FileStamp) -> None:
        self.stamps[path] = stamp

    def keep_only(self, paths: set[str]) -> None:
        for path in self.stamps.keys() - paths:
            del self.stamps[path]

    def forget(self, path: str) -> None:
        self.stamps.pop(path, None)
