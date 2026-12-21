import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path

from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.state.folder import Folder

_LOG = logging.getLogger(__name__)
_RENAME = "now goes by"
_NAME_IN_A_RENAME_LINE = re.compile(rf"^\S+ \S+ {_RENAME} (\S+)$", re.MULTILINE)


def _with_lines(notes: str, new_lines: list[str]) -> str:
    return "".join(f"{line}\n" for line in [*notes.strip().splitlines(), *new_lines])


def _topic_in(file: Path) -> Topic:
    return Topic(file.stem)


def _unless_badly_named[S: Subject](file: Path, subject_in: Callable[[Path], S]) -> S | None:
    try:
        return subject_in(file)
    except ValueError as error:
        _LOG.warning("%s: skipping a badly named notes file: %s", file.name, error)
        return None


@dataclass(frozen=True)
class Notes:
    folder: Folder
    timezone: tzinfo

    @property
    def root(self) -> Path:
        return self.folder.path

    def topics(self) -> list[Topic]:
        files = sorted((self.root / "topics").glob("*.md"))
        return [topic for file in files if (topic := _unless_badly_named(file, _topic_in))]

    def viewers(self) -> list[Viewer]:
        """Every viewer with notes, under the name they were last seen with."""
        files = sorted((self.root / "viewers").glob("*.md"))
        return [viewer for file in files if (viewer := _unless_badly_named(file, self._viewer_in))]

    def read(self, subject: Subject) -> str:
        return self.folder.read(self._file_of(subject)).strip()

    def append(self, statements: list[Statement]) -> None:
        lines_by_subject: dict[Subject, list[str]] = {}
        for statement in statements:
            lines_by_subject.setdefault(statement.subject, []).append(statement.render(self.timezone))
        for subject, new_lines in lines_by_subject.items():
            self._append_lines(subject, new_lines)

    def record_names(self, viewers: Iterable[Viewer], at: datetime) -> None:
        with_notes = ((viewer, self._file_of(viewer)) for viewer in viewers)
        renamed = [viewer for viewer, file in with_notes if file.exists() and viewer.name not in self._names_in(file)]
        self.append([Statement(viewer, at, f"{_RENAME} {viewer.name}") for viewer in renamed])

    def _viewer_in(self, file: Path) -> Viewer:
        viewer_id = file.stem.rpartition("-")[2]
        return Viewer(viewer_id, self._names_in(file)[-1])

    def _names_in(self, viewer_file: Path) -> list[str]:
        name_at_first_sight = viewer_file.stem.rpartition("-")[0]
        return [name_at_first_sight, *_NAME_IN_A_RENAME_LINE.findall(self.folder.read(viewer_file))]

    def _append_lines(self, subject: Subject, new_lines: list[str]) -> None:
        self.folder.rewrite(self._file_of(subject), lambda notes: _with_lines(notes, new_lines))

    def _file_of(self, subject: Subject) -> Path:
        match subject:
            case Topic(name=name):
                return self.root / "topics" / f"{name}.md"
            case Viewer(id=viewer_id, name=name):
                return self._viewer_file_with(viewer_id) or self.root / "viewers" / f"{name}-{viewer_id}.md"

    def _viewer_file_with(self, viewer_id: str) -> Path | None:
        files = sorted((self.root / "viewers").glob(f"*-{viewer_id}.md"))
        return files[0] if files else None
