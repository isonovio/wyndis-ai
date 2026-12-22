from collections.abc import Iterable
from datetime import UTC, datetime, timedelta, tzinfo

import msgspec

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_REMOVED = "[removed by a moderator]"


class _Kind(msgspec.Struct):
    message_type: str


class _ChatLine(msgspec.Struct, frozen=True):
    timestamp: int

    @property
    def at(self) -> datetime:
        return _EPOCH + timedelta(microseconds=self.timestamp)

    def _time(self, timezone: tzinfo) -> str:
        return f"{self.at.astimezone(timezone):%H:%M:%S}"


class Author(msgspec.Struct, frozen=True):
    id: str
    name: str
    display_name: str


class ChatMessage(_ChatLine, frozen=True):
    author: Author
    message: str
    message_id: str

    def render(self, timezone: tzinfo) -> str:
        return f"{self._time(timezone)} {self.author.display_name}: {self.message}"


class MessageDeletion(_ChatLine, frozen=True):
    message: str
    target_message_id: str

    def render(self, timezone: tzinfo) -> str:
        return f'{self._time(timezone)} {_REMOVED} the message "{self.message}"'


class BannedAuthor(msgspec.Struct, frozen=True):
    target_id: str


class ViewerBan(_ChatLine, frozen=True):
    """A ban or a timeout."""

    author: BannedAuthor
    banned_user: str

    def render(self, timezone: tzinfo) -> str:
        return f"{self._time(timezone)} {_REMOVED} every message by {self.banned_user} before this"


class ChatClearing(_ChatLine, frozen=True):
    def render(self, timezone: tzinfo) -> str:
        return f"{self._time(timezone)} {_REMOVED} every message before this"


type ChatEntry = ChatMessage | MessageDeletion | ViewerBan | ChatClearing


def parse_chat_line(line: bytes) -> ChatEntry | None:
    match msgspec.json.decode(line, type=_Kind).message_type:
        case "text_message":
            return msgspec.json.decode(line, type=ChatMessage)
        case "delete_message":
            return msgspec.json.decode(line, type=MessageDeletion)
        case "ban_user":
            return msgspec.json.decode(line, type=ViewerBan)
        case "clear_chat":
            return msgspec.json.decode(line, type=ChatClearing)
        case _:
            return None


def without_removed(entries: Iterable[ChatEntry]) -> list[ChatMessage]:
    """The messages that no later entry removes."""
    messages: list[ChatMessage] = []
    for entry in entries:
        match entry:
            case ChatMessage():
                messages.append(entry)
            case MessageDeletion():
                messages = [message for message in messages if message.message_id != entry.target_message_id]
            case ViewerBan():
                messages = [message for message in messages if message.author.id != entry.author.target_id]
            case ChatClearing():
                messages = []
    return messages
