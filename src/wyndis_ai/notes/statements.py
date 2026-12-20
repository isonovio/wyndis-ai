import re
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Literal

type SubjectKind = Literal["viewer", "topic"]

_NAME_OF = {"viewer": re.compile(r"[a-z0-9_]{1,25}"), "topic": re.compile(r"[a-z0-9]+(?:-[a-z0-9]+){0,7}")}
_LONGEST_NAME = 40


def is_subject_name(kind: str, name: str) -> bool:
    name_of_this_kind = _NAME_OF.get(kind)
    return bool(name_of_this_kind and name_of_this_kind.fullmatch(name)) and len(name) <= _LONGEST_NAME


@dataclass(frozen=True, order=True)
class Subject:
    kind: SubjectKind
    name: str

    def __post_init__(self) -> None:
        if not is_subject_name(self.kind, self.name):
            raise ValueError(f"not a subject: {self}")

    def __str__(self) -> str:
        return f"{self.kind} {self.name}"


@dataclass(frozen=True)
class Statement:
    subject: Subject
    at: datetime
    text: str

    def render(self, timezone: tzinfo) -> str:
        return f"{self.at.astimezone(timezone):%Y-%m-%d %H:%M} {self.text}"
