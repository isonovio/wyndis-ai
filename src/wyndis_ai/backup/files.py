from pathlib import Path
from typing import Self

import msgspec


class FileState(msgspec.Struct, frozen=True):
    size: int
    modified_ns: int

    @classmethod
    def of(cls, file: Path) -> Self:
        status = file.stat()
        return cls(status.st_size, status.st_mtime_ns)


def belongs_in_backup(key: str) -> bool:
    return all(part and not part.startswith(".") for part in key.split("/"))


def file_states(folder: Path) -> dict[str, FileState]:
    keys = (path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
    return {key: FileState.of(folder / key) for key in keys if belongs_in_backup(key)}
