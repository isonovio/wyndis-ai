from datetime import UTC, datetime, timedelta

import msgspec

from wyndis_ai.chat.messages import Author, ChatMessage

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
START = datetime(2026, 12, 19, 19, tzinfo=UTC)


def minute_after_start(count: int) -> datetime:
    return START + timedelta(minutes=count)


def chat_message_at(minute: int, text: str) -> ChatMessage:
    microseconds = (minute_after_start(minute) - _EPOCH) // timedelta(microseconds=1)
    return ChatMessage(microseconds, Author("200000001", "viewer1", "Viewer1"), text)


def chat_line(message: ChatMessage) -> bytes:
    return msgspec.json.encode({"message_type": "text_message", **msgspec.to_builtins(message)}) + b"\n"
