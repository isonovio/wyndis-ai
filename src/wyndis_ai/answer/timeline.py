from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from itertools import groupby

from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.speech.entries import SpeechEntry, join_by_minute
from wyndis_ai.utils.escaping import escape_tags


@dataclass(frozen=True)
class _Line:
    at: datetime
    text: str


def _speech_line(minute: SpeechEntry, timezone: tzinfo) -> _Line:
    return _Line(minute.at, f"{minute.at.astimezone(timezone):%H:%M} [speech] {minute.text}")


def _render_one_date(local_date: date, lines: list[_Line]) -> str:
    texts = (escape_tags(line.text) for line in lines)
    return "\n".join([f'<chat_and_speech date="{local_date}">', *texts, "</chat_and_speech>"])


def render_timeline_block(
    chat_messages: Sequence[ChatMessage], speech_entries: Sequence[SpeechEntry], timezone: tzinfo
) -> str:
    """Chat lines and one speech line a minute in order of time, a minute's speech before its chat."""
    speech_lines = [_speech_line(minute, timezone) for minute in join_by_minute(speech_entries)]
    chat_lines = [_Line(message.at, message.render(timezone)) for message in chat_messages]
    in_order_of_time = sorted([*speech_lines, *chat_lines], key=lambda line: line.at)
    by_local_date = groupby(in_order_of_time, key=lambda line: line.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date)) for local_date, on_date in by_local_date)
