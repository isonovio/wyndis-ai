import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


def fingerprint_of_content(content: bytes) -> str:
    """The SHA-256 of the content in hex."""
    return hashlib.sha256(content).hexdigest()


def fingerprint_of(file: Path) -> str | None:
    """The fingerprint of a file's content, or None when there is no such file."""
    return fingerprint_of_content(file.read_bytes()) if file.is_file() else None


@dataclass(frozen=True)
class Difference:
    replaced: list[str]
    created: list[str]
    deleted: list[str]

    @property
    def paths(self) -> list[str]:
        return sorted([*self.replaced, *self.created, *self.deleted])


def compare(before: Mapping[str, str | None], after: Mapping[str, str | None]) -> Difference:
    """Sorts out the paths whose fingerprints differ; a path that is missing or None on a side has no file there."""
    difference = Difference(replaced=[], created=[], deleted=[])
    for path in sorted(before.keys() | after.keys()):
        match before.get(path), after.get(path):
            case None, None:
                pass
            case None, str():
                difference.created.append(path)
            case str(), None:
                difference.deleted.append(path)
            case str(old), str(new):
                if new != old:
                    difference.replaced.append(path)
    return difference
