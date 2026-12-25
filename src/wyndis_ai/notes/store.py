import asyncio
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from pathlib import Path

from wyndis_ai.notes.statements import Statement, Subject, Viewer, WholeCommunity
from wyndis_ai.state.files import read_text, write_in_one_rename
from wyndis_ai.state.folder import Folder
from wyndis_ai.utils.budget import newest_within

_LOG = logging.getLogger(__name__)
_RENAME = "now goes by"
_NAME_IN_A_RENAME_LINE = re.compile(rf"^\S+ \S+ {_RENAME} (\S+)$", re.MULTILINE)


def _with_lines(notes: str, new_lines: list[str]) -> str:
    return "".join(f"{line}\n" for line in [*notes.strip().splitlines(), *new_lines])


def _names_in(viewer_file: Path) -> list[str]:
    name_at_first_sight = viewer_file.stem.rpartition("-")[0]
    return [name_at_first_sight, *_NAME_IN_A_RENAME_LINE.findall(read_text(viewer_file))]


def _viewer_unless_badly_named(file: Path) -> Viewer | None:
    try:
        return Viewer(file.stem.rpartition("-")[2], _names_in(file)[-1])
    except ValueError as error:
        _LOG.warning("%s: skipping a badly named notes file: %s", file, error)
        return None


@dataclass(frozen=True)
class Notes:
    """Whoever decides what to add by reading the notes holds `update_lock` until it is added, so that nobody else adds
    the same meanwhile. Channels that share notes must be given the same `Notes`, since the lock is its own."""

    folder: Folder
    timezone: tzinfo
    max_community_characters: int
    update_lock: asyncio.Lock = field(default_factory=asyncio.Lock, compare=False)

    @property
    def root(self) -> Path:
        return self.folder.root

    def viewers(self) -> list[Viewer]:
        """Every viewer with notes, under the name they were last seen with."""
        files = sorted((self.root / "viewers").glob("*.md"))
        return [viewer for file in files if (viewer := _viewer_unless_badly_named(file))]

    def read(self, subject: Subject) -> str:
        """Every statement about a viewer, and the newest about the community that fit `max_community_characters`."""
        statements = read_text(self._file_of(subject)).strip()
        match subject:
            case WholeCommunity():
                return "\n".join(newest_within(statements.splitlines(), self.max_community_characters))
            case Viewer():
                return statements

    def append(self, statements: list[Statement]) -> None:
        lines_by_subject: dict[Subject, list[str]] = {}
        for statement in statements:
            lines_by_subject.setdefault(statement.subject, []).append(statement.render(self.timezone))
        for subject, new_lines in lines_by_subject.items():
            self._append_lines(subject, new_lines)

    def record_names(self, viewers: Iterable[Viewer], at: datetime) -> None:
        with_notes = ((viewer, self._file_of(viewer)) for viewer in viewers)
        renamed = [viewer for viewer, file in with_notes if file.exists() and viewer.name not in _names_in(file)]
        self.append([Statement(viewer, at, f"{_RENAME} {viewer.name}") for viewer in renamed])

    def _append_lines(self, subject: Subject, new_lines: list[str]) -> None:
        """Rewrites the file whole, under the lock, so no other change lands between the read and the rename."""
        file = self._file_of(subject)
        with self.folder.state.lock():
            write_in_one_rename(file, _with_lines(read_text(file), new_lines).encode())

    def _file_of(self, subject: Subject) -> Path:
        match subject:
            case WholeCommunity():
                return self.folder.file("community.md")
            case Viewer(id=viewer_id, name=name):
                return self._viewer_file_with(viewer_id) or self.folder.file(f"viewers/{name}-{viewer_id}.md")

    def _viewer_file_with(self, viewer_id: str) -> Path | None:
        files = sorted((self.root / "viewers").glob(f"*-{viewer_id}.md"))
        return files[0] if files else None
