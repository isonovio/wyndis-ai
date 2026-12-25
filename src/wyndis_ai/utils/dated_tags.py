from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, tzinfo
from itertools import groupby

from wyndis_ai.utils.escaping import escape_tags


@dataclass(frozen=True)
class TimedLine:
    at: datetime
    text: str


def render_in_dated_tags(tag: str, lines: Iterable[TimedLine], timezone: tzinfo, **attributes: str) -> str:
    """
    <{tag} {attribute}="{value}" date="{YYYY-MM-DD}">
    {line}
    …
    </{tag}>
    …
    """
    opening = " ".join([f"<{tag}", *(f'{name}="{value}"' for name, value in attributes.items())])
    by_local_date = groupby(lines, key=lambda line: line.at.astimezone(timezone).date())
    return "\n".join(
        "\n".join([f'{opening} date="{local_date}">', *(escape_tags(line.text) for line in on_date), f"</{tag}>"])
        for local_date, on_date in by_local_date
    )
