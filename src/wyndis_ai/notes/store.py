import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, tzinfo
from pathlib import Path

from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.partial_files import write_in_one_rename

_RENAME = "now goes by"
_NAME_IN_A_RENAME_LINE = re.compile(rf"^\S+ \S+ {_RENAME} (\S+)$", re.MULTILINE)


@dataclass(frozen=True)
class Notes:
    root: Path
    timezone: tzinfo

    def topics(self) -> list[Topic]:
        names = sorted(file.stem for file in (self.root / "topics").glob("*.md"))
        return [Topic(name) for name in names]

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
        renamed = [
            viewer for viewer in viewers if self.read(viewer) and viewer.name not in self._names_recorded_for(viewer)
        ]
        self.append([Statement(viewer, at, f"{_RENAME} {viewer.name}") for viewer in renamed])

    def _append_lines(self, subject: Subject, new_lines: list[str]) -> None:
        file = self._file_of(subject)
        file.parent.mkdir(parents=True, exist_ok=True)
        lines = [*self.read(subject).splitlines(), *new_lines]
        write_in_one_rename(file, "".join(f"{line}\n" for line in lines).encode())

    def _file_of(self, subject: Subject) -> Path:
        match subject:
            case Topic(name=name):
                return self.root / "topics" / f"{name}.md"
            case Viewer(id=viewer_id, name=name):
                return self._viewer_file_with(viewer_id) or self.root / "viewers" / f"{name}-{viewer_id}.md"

    def _viewer_file_with(self, viewer_id: str) -> Path | None:
        files = sorted((self.root / "viewers").glob(f"*-{viewer_id}.md"))
        return files[0] if files else None

    def _names_recorded_for(self, viewer: Viewer) -> set[str]:
        name_at_first_sight = self._file_of(viewer).stem.rsplit("-", 1)[0]
        return {name_at_first_sight, *_NAME_IN_A_RENAME_LINE.findall(self.read(viewer))}
