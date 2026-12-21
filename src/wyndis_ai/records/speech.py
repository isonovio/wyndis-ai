from collections.abc import Iterable
from datetime import date, datetime, tzinfo
from itertools import groupby
from typing import Annotated, Self

import msgspec

from wyndis_ai.utils.escaping import escape_tags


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


def _render_one_date(local_date: date, minutes: list[SpeechEntry], timezone: tzinfo) -> str:
    lines = (f"{minute.at.astimezone(timezone):%H:%M} {minute.text}" for minute in minutes)
    return "\n".join([f'<speech date="{local_date}">', *map(escape_tags, lines), "</speech>"])


def render_speech_block(entries: Iterable[SpeechEntry], timezone: tzinfo) -> str:
    """One `HH:MM text` line for each minute in which something was said."""
    by_local_date = groupby(join_by_minute(entries), key=lambda minute: minute.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date), timezone) for local_date, on_date in by_local_date)
