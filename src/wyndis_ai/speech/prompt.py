from collections.abc import Iterable
from datetime import tzinfo

from wyndis_ai.records.speech import SpeechEntry, join_by_minute
from wyndis_ai.utils.dated_tags import TimedLine, render_in_dated_tags

_DIGEST_REQUEST = "Write the digest of the speech above."


def render_speech_block(entries: Iterable[SpeechEntry], timezone: tzinfo) -> str:
    """One `HH:MM text` line for each minute in which something was said."""
    lines = [
        TimedLine(minute.at, f"{minute.at.astimezone(timezone):%H:%M} {minute.text}")
        for minute in join_by_minute(entries)
    ]
    return render_in_dated_tags("speech", lines, timezone)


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
