import fcntl
import logging
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from wyndis_ai.state.partial_files import write_in_one_rename

_LOG = logging.getLogger(__name__)
_LOCK_FILE = ".state.lock"
_DELETIONS_FOLDER = ".deleted"


@dataclass(frozen=True)
class Batch:
    """Changes made while `State.batch()` holds the lock. Inside it, write only through the batch: a folder
    would wait for the lock that its own process holds."""

    state: "State"

    def write(self, file: Path, content: bytes) -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        write_in_one_rename(file, content)

    def delete(self, file: Path) -> None:
        """Removes the file and leaves a marker, so the backup removes its copy too and does not restore it."""
        file.unlink()
        marker = self.state.root / _DELETIONS_FOLDER / self.state.key_of(file)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()


@dataclass(frozen=True)
class State:
    """The program's data folder. Its files are rewritten and deleted while holding a lock that every process
    on the same disk takes, so a change from outside the service never lands in the middle of one of its own."""

    root: Path

    def folder(self, path: Path) -> "Folder":
        if not path.is_relative_to(self.root):
            raise ValueError(f"{path} is not in the data folder {self.root}")
        return Folder(self, path)

    def key_of(self, file: Path) -> str:
        return file.relative_to(self.root).as_posix()

    def file_of(self, key: str) -> Path:
        return self.root / key

    @contextmanager
    def batch(self) -> Generator[Batch]:
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / _LOCK_FILE).open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            yield Batch(self)

    def deleted_keys(self) -> list[str]:
        markers = self.root / _DELETIONS_FOLDER
        return sorted(marker.relative_to(markers).as_posix() for marker in markers.rglob("*") if marker.is_file())

    def forget_deletion(self, key: str) -> None:
        (self.root / _DELETIONS_FOLDER / key).unlink(missing_ok=True)


@dataclass(frozen=True)
class Folder:
    """A folder in the data folder, handed to the code that owns the files in it. Reading and writing whole
    files go through it; appending needs nothing from it."""

    state: State
    path: Path

    def read(self, file: Path) -> str:
        """The file's text, empty for a missing file. A review may have pushed anything, so bytes that are not
        UTF-8 read as replacement characters."""
        try:
            content = file.read_bytes()
        except FileNotFoundError:
            return ""
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError as error:
            _LOG.warning("%s: reading with replacement characters: %s", self.state.key_of(file), error)
            return content.decode("utf-8", errors="replace")

    def write(self, file: Path, content: bytes) -> None:
        with self.state.batch() as batch:
            batch.write(file, content)

    def rewrite(self, file: Path, change: Callable[[str], str]) -> None:
        """Writes what `change` makes of the file's text, empty for a missing file, with no other change between."""
        with self.state.batch() as batch:
            batch.write(file, change(self.read(file)).encode())
