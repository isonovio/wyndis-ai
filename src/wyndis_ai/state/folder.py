import fcntl
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

_LOCK_FILE = ".state.lock"
_DELETIONS_FOLDER = ".deleted"


def _is_plain_relative_path(name: str) -> bool:
    return all(part and not part.startswith(".") for part in name.split("/"))


@dataclass(frozen=True)
class State:
    """A folder that holds a program's state, whose files are named by keys: their paths inside it with `/`
    separators. A name that starts with a dot is the state's own working file and never one of its files. How each
    file is read and written is up to the code that owns it, which takes the lock around a change that must not
    interleave with another process's."""

    root: Path

    def is_valid_key(self, key: str) -> bool:
        return _is_plain_relative_path(key)

    def file_of(self, key: str) -> Path:
        if not self.is_valid_key(key):
            raise ValueError(f"not a key of a file in the state: {key!r}")
        return self.root / key

    def key_of(self, file: Path) -> str:
        return file.relative_to(self.root).as_posix()

    def keys(self) -> list[str]:
        keys = (self.key_of(path) for path in self.root.rglob("*") if path.is_file())
        return sorted(key for key in keys if self.is_valid_key(key))

    def folder(self, key: str) -> "Folder":
        return Folder(self, self.file_of(key))

    @contextmanager
    def lock(self) -> Generator[None]:
        """An exclusive lock that every process on the same disk takes on the same file; it waits until free."""
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / _LOCK_FILE).open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield

    def delete(self, key: str) -> None:
        """Removes the file and records that it was deleted on purpose, until the record is forgotten."""
        self.file_of(key).unlink()
        record = self.root / _DELETIONS_FOLDER / key
        record.parent.mkdir(parents=True, exist_ok=True)
        record.touch()

    def deleted_keys(self) -> list[str]:
        records = self.root / _DELETIONS_FOLDER
        return sorted(record.relative_to(records).as_posix() for record in records.rglob("*") if record.is_file())

    def forget_deletion(self, key: str) -> None:
        (self.root / _DELETIONS_FOLDER / key).unlink(missing_ok=True)


@dataclass(frozen=True)
class Folder:
    """A folder in a state, handed to the code that owns the files in it, which names them relative to it."""

    state: State
    path: Path

    def file(self, name: str) -> Path:
        if not _is_plain_relative_path(name):
            raise ValueError(f"not a name of a file in the folder: {name!r}")
        return self.path / name
