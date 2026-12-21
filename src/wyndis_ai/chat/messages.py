from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import groupby
from typing import Self

import msgspec

from wyndis_ai.utils.escaping import escape_tags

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


def _render_one_date(local_date: date, chat_messages: list[ChatMessage], timezone: tzinfo) -> str:
    lines = (escape_tags(message.render(timezone)) for message in chat_messages)
    return "\n".join([f'<chat_messages date="{local_date}">', *lines, "</chat_messages>"])


def render_chat_block(chat_messages: list[ChatMessage], timezone: tzinfo) -> str:
    by_local_date = groupby(chat_messages, key=lambda message: message.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date), timezone) for local_date, on_date in by_local_date)
