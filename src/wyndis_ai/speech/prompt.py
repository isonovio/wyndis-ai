from collections.abc import Iterable
from datetime import date, tzinfo
from itertools import groupby

from wyndis_ai.records.speech import SpeechEntry, join_by_minute
from wyndis_ai.utils.escaping import escape_tags

_DIGEST_REQUEST = "Write the digest of the speech above."


def _render_one_date(local_date: date, minutes: list[SpeechEntry], timezone: tzinfo) -> str:
    lines = (f"{minute.at.astimezone(timezone):%H:%M} {minute.text}" for minute in minutes)
    return "\n".join([f'<speech date="{local_date}">', *map(escape_tags, lines), "</speech>"])


def render_speech_block(entries: Iterable[SpeechEntry], timezone: tzinfo) -> str:
    """One `HH:MM text` line for each minute in which something was said."""
    by_local_date = groupby(join_by_minute(entries), key=lambda minute: minute.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date), timezone) for local_date, on_date in by_local_date)


def digest_request(entries: Iterable[SpeechEntry], timezone: tzinfo) -> str:
    """
    <speech date="{YYYY-MM-DD}">
    {HH:MM} {speech}
    …
    </speech>
    …
    Write the digest of the speech above.
    """
    return f"{render_speech_block(entries, timezone)}\n{_DIGEST_REQUEST}"
