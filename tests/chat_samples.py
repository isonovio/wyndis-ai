from datetime import UTC, datetime, timedelta

import msgspec

from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.records.chat import ChatMessage, MessageDeletion

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
START = datetime(2026, 12, 19, 19, tzinfo=UTC)
VIEWER1 = TwitchUser("200000001", "viewer1", "Viewer1")
VIEWER9 = TwitchUser("200000009", "viewer9", "Viewer9")


def minute_after_start(count: int) -> datetime:
    return START + timedelta(minutes=count)


def chat_message_at(minute: int, text: str) -> ChatMessage:
    microseconds = (minute_after_start(minute) - _EPOCH) // timedelta(microseconds=1)
    return ChatMessage(microseconds, VIEWER1, text, f"{minute}:{text}")


def deletion_at(minute: int, message: ChatMessage) -> MessageDeletion:
    return MessageDeletion(chat_message_at(minute, "").timestamp, message.message, message.message_id)


def deletion_line(deletion: MessageDeletion) -> bytes:
    return msgspec.json.encode({"message_type": "delete_message", **msgspec.to_builtins(deletion)}) + b"\n"


def chat_line(message: ChatMessage) -> bytes:
    return msgspec.json.encode({"message_type": "text_message", **msgspec.to_builtins(message)}) + b"\n"
