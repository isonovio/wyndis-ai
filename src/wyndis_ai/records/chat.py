from datetime import UTC, datetime, timedelta, tzinfo
from typing import Self

import msgspec

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class _Kind(msgspec.Struct):
    message_type: str


class Author(msgspec.Struct, frozen=True):
    id: str
    name: str
    display_name: str


class ChatMessage(msgspec.Struct, frozen=True):
    timestamp: int
    author: Author
    message: str

    @classmethod
    def parse(cls, line: bytes) -> Self | None:
        kind = msgspec.json.decode(line, type=_Kind)
        return msgspec.json.decode(line, type=cls) if kind.message_type == "text_message" else None

    @property
    def at(self) -> datetime:
        return _EPOCH + timedelta(microseconds=self.timestamp)

    def render(self, timezone: tzinfo) -> str:
        return f"{self.at.astimezone(timezone):%H:%M:%S} {self.author.display_name}: {self.message}"
