from collections.abc import Sequence
from datetime import date, datetime, tzinfo
from itertools import groupby
from typing import Annotated, Self

import msgspec

from wyndis_ai.tags import escape_tags


class SpeechEntry(msgspec.Struct, frozen=True):
    at: Annotated[datetime, msgspec.Meta(tz=True)]
    text: str

    @classmethod
    def parse(cls, line: bytes) -> Self:
        return msgspec.json.decode(line, type=cls)

    def to_line(self) -> bytes:
        return msgspec.json.encode(self) + b"\n"


def _render_one_date(local_date: date, entries: list[SpeechEntry], timezone: tzinfo) -> str:
    by_local_minute = groupby(entries, key=lambda entry: f"{entry.at.astimezone(timezone):%H:%M}")
    lines = (f"{minute} {' '.join(entry.text for entry in in_minute)}" for minute, in_minute in by_local_minute)
    return "\n".join([f'<speech date="{local_date}">', *map(escape_tags, lines), "</speech>"])


def render_speech_block(entries: Sequence[SpeechEntry], timezone: tzinfo) -> str:
    """One `HH:MM text` line for each minute in which something was said."""
    by_local_date = groupby(entries, key=lambda entry: entry.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date), timezone) for local_date, on_date in by_local_date)
