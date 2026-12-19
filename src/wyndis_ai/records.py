from datetime import UTC, datetime, timedelta, tzinfo
from typing import Self

import msgspec

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class Author(msgspec.Struct, frozen=True):
    display_name: str


class ChatMessage(msgspec.Struct, frozen=True):
    timestamp: int
    author: Author
    message: str

    @classmethod
    def parse(cls, line: bytes) -> Self | None:
        raw = msgspec.json.decode(line)
        return msgspec.convert(raw, type=cls) if raw["message_type"] == "text_message" else None

    @property
    def at(self) -> datetime:
        return _EPOCH + timedelta(microseconds=self.timestamp)

    def render(self, tz: tzinfo) -> str:
        return f"{self.at.astimezone(tz):%H:%M:%S} {self.author.display_name}: {self.message}"
