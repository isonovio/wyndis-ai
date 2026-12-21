from collections.abc import Iterable
from datetime import datetime
from typing import Annotated, Self

import msgspec


class SpeechEntry(msgspec.Struct, frozen=True):
    at: Annotated[datetime, msgspec.Meta(tz=True)]
    text: str

    @classmethod
    def parse(cls, line: bytes) -> Self:
        return msgspec.json.decode(line, type=cls)

    def to_line(self) -> bytes:
        return msgspec.json.encode(self) + b"\n"


def join_by_minute(entries: Iterable[SpeechEntry]) -> list[SpeechEntry]:
    """One entry for each minute in which something was said, at the start of that minute."""
    texts_by_minute: dict[datetime, list[str]] = {}
    for entry in entries:
        texts_by_minute.setdefault(entry.at.replace(second=0, microsecond=0), []).append(entry.text)
    return [SpeechEntry(minute, " ".join(texts)) for minute, texts in texts_by_minute.items()]
