from dataclasses import dataclass
from datetime import tzinfo
from itertools import groupby
from pathlib import Path

from wyndis_ai.notes.statements import Statement, Subject, SubjectKind, is_subject_name
from wyndis_ai.partial_files import write_in_one_rename

_FOLDER_OF: dict[SubjectKind, str] = {"viewer": "viewers", "topic": "topics"}


@dataclass(frozen=True)
class Notes:
    root: Path
    timezone: tzinfo

    def subjects(self) -> list[Subject]:
        return sorted(subject for kind in _FOLDER_OF for subject in self._subjects_of(kind))

    def read(self, subject: Subject) -> str:
        file = self._file_of(subject)
        return file.read_text("utf-8").strip() if file.exists() else ""

    def render(self, subjects: list[Subject]) -> str:
        texts = ((subject, self.read(subject)) for subject in subjects)
        return "\n\n".join(f"{subject}\n{text}" for subject, text in texts if text)

    def append(self, statements: list[Statement]) -> None:
        in_subject_order = sorted(statements, key=lambda statement: statement.subject)
        for subject, about_subject in groupby(in_subject_order, key=lambda statement: statement.subject):
            self._append_lines(subject, [statement.render(self.timezone) for statement in about_subject])

    def _append_lines(self, subject: Subject, new_lines: list[str]) -> None:
        file = self._file_of(subject)
        file.parent.mkdir(parents=True, exist_ok=True)
        lines = [*self.read(subject).splitlines(), *new_lines]
        write_in_one_rename(file, "".join(f"{line}\n" for line in lines).encode())

    def _file_of(self, subject: Subject) -> Path:
        return self.root / _FOLDER_OF[subject.kind] / f"{subject.name}.md"

    def _subjects_of(self, kind: SubjectKind) -> list[Subject]:
        names = (file.stem for file in (self.root / _FOLDER_OF[kind]).glob("*.md"))
        return [Subject(kind, name) for name in names if is_subject_name(kind, name)]
