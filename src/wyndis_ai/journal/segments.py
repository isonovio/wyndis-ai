import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import msgspec

from wyndis_ai.state.files import read_text, write_in_one_rename
from wyndis_ai.state.folder import Folder

_LOG = logging.getLogger(__name__)
_STEM = "%Y%m%dT%H%M%SZ"
_BLANK_LINES = re.compile(r"\n\s*\n")


class Timestamped(Protocol):
    @property
    def at(self) -> datetime: ...


def _stem(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(_STEM)


def _entries_in(digest: str) -> list[str]:
    return _BLANK_LINES.split(digest.strip()) if digest.strip() else []


def _with_entry(digest: str, entry: str) -> str:
    return "\n\n".join([*_entries_in(digest), entry.strip()]) + "\n"


@dataclass(frozen=True)
class Segment[Entry: Timestamped]:
    file: Path
    parse_entry: Callable[[bytes], Entry | None]

    def entries(self, until: datetime) -> list[Entry]:
        complete_lines = self.file.read_bytes().split(b"\n")[:-1]
        entries = (self._parse_one_entry(line) for line in complete_lines)
        return [entry for entry in entries if entry and entry.at <= until]

    def _parse_one_entry(self, line: bytes) -> Entry | None:
        try:
            return self.parse_entry(line)
        except msgspec.DecodeError as error:
            _LOG.warning("%s: skipping unreadable line: %s", self.file, error)
            return None


@dataclass(frozen=True)
class Segments[Entry: Timestamped]:
    folder: Folder
    parse_entry: Callable[[bytes], Entry | None]

    @property
    def root(self) -> Path:
        return self.folder.root

    @property
    def digest_file(self) -> Path:
        return self.folder.file("digest.md")

    def before(self, moment: datetime) -> list[Segment[Entry]]:
        """Segments started at or before `moment`, oldest first."""
        files = sorted(self._segments_folder.glob("*.jsonl"))
        return [Segment(file, self.parse_entry) for file in files if file.stem <= _stem(moment)]

    def start_segment(self, moment: datetime) -> Segment[Entry]:
        self._segments_folder.mkdir(parents=True, exist_ok=True)
        segment = Segment(self._segments_folder / f"{_stem(moment)}.jsonl", self.parse_entry)
        segment.file.touch(exist_ok=False)
        return segment

    def newest_or_first_segment(self, moment: datetime) -> Segment[Entry]:
        existing = self.before(moment)
        return existing[-1] if existing else self.start_segment(moment)

    def closed_segments_awaiting_digest(self, moment: datetime) -> list[Segment[Entry]]:
        digested_until = self._digested_until()
        return [segment for segment in self.before(moment)[:-1] if segment.file.stem > digested_until]

    def live_segments(self, moment: datetime) -> list[Segment[Entry]]:
        return [*self.closed_segments_awaiting_digest(moment), *self.before(moment)[-1:]]

    def finished_files(self, moment: datetime) -> list[Path]:
        """The segments closed by `moment` that have been digested since."""
        digested_until = self._digested_until()
        return [segment.file for segment in self.before(moment)[:-1] if segment.file.stem <= digested_until]

    def digest_entries(self) -> list[str]:
        return _entries_in(read_text(self.digest_file))

    def record_digest_of(self, segment: Segment[Entry], digest_entry: str) -> None:
        """Appends the entry, if there is one, and marks the segment and every older one as digested; both files are
        rewritten whole under the lock, so no other change lands between a read and its rename."""
        with self.folder.state.lock():
            if digest_entry.strip():
                write_in_one_rename(self.digest_file, _with_entry(read_text(self.digest_file), digest_entry).encode())
            write_in_one_rename(self._digested_until_file, segment.file.stem.encode())

    def _digested_until(self) -> str:
        """The stem of the last digested segment, empty before the first."""
        return read_text(self._digested_until_file).strip()

    @property
    def _segments_folder(self) -> Path:
        return self.folder.file("segments")

    @property
    def _digested_until_file(self) -> Path:
        return self.folder.file("digested-until.txt")
