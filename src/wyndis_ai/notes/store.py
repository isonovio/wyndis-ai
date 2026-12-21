import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path, PurePath

from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.state.folder import Folder

_RENAME = "now goes by"
_NAME_IN_A_RENAME_LINE = re.compile(rf"^\S+ \S+ {_RENAME} (\S+)$", re.MULTILINE)


def _id_in(viewer_file: Path) -> str:
    return viewer_file.stem.rsplit("-", 1)[-1]


def _names_in(viewer_file: Path) -> list[str]:
    name_at_first_sight = viewer_file.stem.rsplit("-", 1)[0]
    return [name_at_first_sight, *_NAME_IN_A_RENAME_LINE.findall(viewer_file.read_text("utf-8"))]


def _with_lines(notes: str, new_lines: list[str]) -> str:
    return "".join(f"{line}\n" for line in [*notes.strip().splitlines(), *new_lines])


def _names_a_subject(subject: Callable[[], Subject]) -> bool:
    try:
        subject()
    except ValueError:
        return False
    return True


def is_notes_file(path_in_notes_folder: PurePath) -> bool:
    """Whether a path inside a channel's notes folder is named as the store names a topic's or a viewer's file."""
    match path_in_notes_folder.parts:
        case ("topics", file_name) if file_name.endswith(".md"):
            return _names_a_subject(lambda: Topic(file_name.removesuffix(".md")))
        case ("viewers", file_name) if file_name.endswith(".md"):
            name, _, viewer_id = file_name.removesuffix(".md").rpartition("-")
            return _names_a_subject(lambda: Viewer(viewer_id, name))
        case _:
            return False


@dataclass(frozen=True)
class Notes:
    folder: Folder
    timezone: tzinfo

    @property
    def root(self) -> Path:
        return self.folder.path

    def topics(self) -> list[Topic]:
        names = sorted(file.stem for file in (self.root / "topics").glob("*.md"))
        return [Topic(name) for name in names]

    def viewers(self) -> list[Viewer]:
        """Every viewer with notes, under the name they were last seen with."""
        files = sorted((self.root / "viewers").glob("*-*.md"))
        return [Viewer(_id_in(file), _names_in(file)[-1]) for file in files if _id_in(file).isdecimal()]

    def read(self, subject: Subject) -> str:
        file = self._file_of(subject)
        return file.read_text("utf-8").strip() if file.exists() else ""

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
