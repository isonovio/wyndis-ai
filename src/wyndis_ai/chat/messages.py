from datetime import UTC, datetime, timedelta, tzinfo
from typing import Self

import msgspec

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class _Kind(msgspec.Struct):
    message_type: str


class Author(msgspec.Struct, frozen=True):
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


def escape_tags(text: str) -> str:
    return text.replace("<", "&lt;")


def render_chat_block(chat_messages: list[ChatMessage], timezone: tzinfo) -> str:
    date = chat_messages[0].at.astimezone(timezone).date()
    lines = (escape_tags(message.render(timezone)) for message in chat_messages)
    return "\n".join([f'<chat_messages date="{date}">', *lines, "</chat_messages>"])
