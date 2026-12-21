import fcntl
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

_LOCK_FILE = ".state.lock"
_DELETIONS_FOLDER = ".deleted"


def _is_plain_relative_path(path: str) -> bool:
    return all(part and not part.startswith(".") for part in path.split("/"))


@dataclass(frozen=True)
class State:
    """A folder that holds a program's state, whose files are named by their paths inside it with `/` separators. A
    name that starts with a dot is one of the state's bookkeeping files and never one of its files. How each file is
    read and written is up to the code that owns it, which takes the lock around a change that must not interleave
    with another process's."""

    root: Path

    def is_valid_path(self, path: str) -> bool:
        return _is_plain_relative_path(path)

    def file_of(self, path: str) -> Path:
        if not self.is_valid_path(path):
            raise ValueError(f"not a path of a file in the state: {path!r}")
        return self.root / path

    def path_of(self, file: Path) -> str:
        return file.relative_to(self.root).as_posix()

    def paths(self) -> list[str]:
        paths = (self.path_of(file) for file in self.root.rglob("*") if file.is_file())
        return sorted(path for path in paths if self.is_valid_path(path))

    def folder(self, path: str) -> "Folder":
        return Folder(self, self.file_of(path))

    @contextmanager
    def lock(self) -> Generator[None]:
        """An exclusive lock that every process on the same disk takes on the same file; it waits until free."""
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / _LOCK_FILE).open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def delete(self, path: str) -> None:
        """Removes the file and records that it was deleted on purpose, until the record is forgotten."""
        self.file_of(path).unlink()
        record = self.root / _DELETIONS_FOLDER / path
        record.parent.mkdir(parents=True, exist_ok=True)
        record.touch()

    def deleted_paths(self) -> list[str]:
        records = self.root / _DELETIONS_FOLDER
        return sorted(record.relative_to(records).as_posix() for record in records.rglob("*") if record.is_file())

    def forget_deletion(self, path: str) -> None:
        (self.root / _DELETIONS_FOLDER / path).unlink(missing_ok=True)


@dataclass(frozen=True)
class Folder:
    """A folder in a state, handed to the code that owns the files in it, which names them by their paths in it."""

    state: State
    root: Path

    def file(self, path: str) -> Path:
        if not _is_plain_relative_path(path):
            raise ValueError(f"not a path of a file in the folder: {path!r}")
        return self.root / path
