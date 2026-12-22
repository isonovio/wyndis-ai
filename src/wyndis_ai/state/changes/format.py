from dataclasses import dataclass
from pathlib import Path
from typing import Self

import msgspec

from wyndis_ai.state.files import write_in_one_rename

_FINGERPRINTS_FILE = "fingerprints.json"
_FILES_FOLDER = "files"


class ChangesError(Exception):
    pass


def _contents_under(folder: Path) -> dict[str, bytes]:
    return {file.relative_to(folder).as_posix(): file.read_bytes() for file in folder.rglob("*") if file.is_file()}


@dataclass(frozen=True)
class Changes:
    """Changes to the files of a state: the fingerprint each path had before, None for a file that did not exist, and
    the content each is to have; a path without content is to be deleted. In a folder, `fingerprints.json` maps the
    paths to their fingerprints and `files/<path>` holds the contents."""

    fingerprints_before: dict[str, str | None]
    contents_after: dict[str, bytes]

    @classmethod
    def read(cls, folder: Path) -> Self:
        try:
            fingerprints = msgspec.json.decode((folder / _FINGERPRINTS_FILE).read_bytes(), type=dict[str, str | None])
        except msgspec.DecodeError as error:
            raise ChangesError(f"{_FINGERPRINTS_FILE}: {error}") from error
        contents = _contents_under(folder / _FILES_FOLDER)
        unlisted = sorted(contents.keys() - fingerprints.keys())
        if unlisted:
            raise ChangesError(f"not in {_FINGERPRINTS_FILE}: {', '.join(unlisted)}")
        return cls(fingerprints, contents)

    def write(self, folder: Path) -> None:
        """Creates the folder, which must not exist yet."""
        folder.mkdir(parents=True)
        (folder / _FINGERPRINTS_FILE).write_bytes(msgspec.json.encode(self.fingerprints_before))
        for path, content in self.contents_after.items():
            write_in_one_rename(folder / _FILES_FOLDER / path, content)
