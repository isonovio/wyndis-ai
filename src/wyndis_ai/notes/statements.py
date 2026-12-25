import re
from dataclasses import dataclass
from datetime import datetime, tzinfo

_VIEWER_ID = re.compile(r"[0-9]{1,20}")
_VIEWER_NAME = re.compile(r"[a-z0-9_]{1,25}")


@dataclass(frozen=True)
class WholeCommunity:
    """Everyone in the chat of the channels that keep the notes, taken together."""


@dataclass(frozen=True)
class Viewer:
    id: str
    name: str

    def __post_init__(self) -> None:
        if not _VIEWER_ID.fullmatch(self.id) or not _VIEWER_NAME.fullmatch(self.name):
            raise ValueError(f"not a viewer: {self.name} with id {self.id}")


type Subject = WholeCommunity | Viewer


@dataclass(frozen=True)
class Statement:
    subject: Subject
    at: datetime
    text: str

    def render(self, timezone: tzinfo) -> str:
        return f"{self.at.astimezone(timezone):%Y-%m-%d %H:%M} {self.text}"
