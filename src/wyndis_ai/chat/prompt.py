from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from itertools import groupby
from typing import Annotated

import msgspec

from wyndis_ai.notes.prompt import render_notes
from wyndis_ai.notes.statements import Statement, Viewer, WholeCommunity
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatMessage
from wyndis_ai.utils.escaping import escape_tags
from wyndis_ai.utils.redaction import remove_emails_and_long_numbers

_DIGEST_REQUEST = "Write the digest of the chat above."
_STATEMENTS_REQUEST = "Write the new statements for the notes."
_TIME_FORMAT = "%Y-%m-%d %H:%M"
_TIME_PATTERN = r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$"
_LONGEST_STATEMENT = 300


class _WrittenStatement(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    viewer: str | None
    time: Annotated[str, msgspec.Meta(pattern=_TIME_PATTERN)]
    statement: str


class _Reply(msgspec.Struct, frozen=True, forbid_unknown_fields=True):
    statements: list[_WrittenStatement]


def _json_schema_with_an_object_at_its_root(reply_type: type) -> dict[str, object]:
    (reference,), definitions = msgspec.json.schema_components([reply_type], ref_template="#/$defs/{name}")
    root = definitions.pop(reference["$ref"].rsplit("/", 1)[-1])
    return {**root, "$defs": definitions}


def _render_one_date(local_date: date, chat_messages: list[ChatMessage], timezone: tzinfo) -> str:
    lines = (escape_tags(message.render(timezone)) for message in chat_messages)
    return "\n".join([f'<chat_messages date="{local_date}">', *lines, "</chat_messages>"])


def render_chat_block(chat_messages: list[ChatMessage], timezone: tzinfo) -> str:
    by_local_date = groupby(chat_messages, key=lambda message: message.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date), timezone) for local_date, on_date in by_local_date)


def digest_request(chat_messages: list[ChatMessage], timezone: tzinfo) -> str:
    """
    <chat_messages date="{YYYY-MM-DD}">
    {HH:MM:SS} {display name}: {message}
    …
    </chat_messages>
    …
    Write the digest of the chat above.
    """
    return f"{render_chat_block(chat_messages, timezone)}\n{_DIGEST_REQUEST}"


def _speaker_named(name: str, speakers: dict[str, Viewer]) -> Viewer:
    speakers_by_folded_name = {chat_name.casefold(): viewer for chat_name, viewer in speakers.items()}
    if name.casefold() not in speakers_by_folded_name:
        raise ValueError("a statement is about an unknown viewer")
    return speakers_by_folded_name[name.casefold()]


@dataclass(frozen=True)
class StatementExtractor:
    read_system_blocks: Callable[[], list[str]]
    timezone: tzinfo

    @property
    def reply_schema(self) -> dict[str, object]:
        return _json_schema_with_an_object_at_its_root(_Reply)

    def compose_request(self, notes: Notes, speakers: dict[str, Viewer], chat_messages: list[ChatMessage]) -> str:
        """
        <notes>
        community
        {YYYY-MM-DD HH:MM} {statement}
        …

        viewer {chat name}
        {YYYY-MM-DD HH:MM} {statement}
        …
        </notes>
        <chat_messages date="{YYYY-MM-DD}">
        {HH:MM:SS} {display name}: {message}
        …
        </chat_messages>
        …
        Write the new statements for the notes.
        """
        known = escape_tags(render_notes(notes, speakers))
        chat_block = render_chat_block(chat_messages, self.timezone)
        return f"<notes>\n{known}\n</notes>\n{chat_block}\n{_STATEMENTS_REQUEST}"

    def parse_statements(
        self, model_reply: str, speakers: dict[str, Viewer], start: datetime, end: datetime
    ) -> tuple[list[Statement], list[str]]:
        """The statements that pass every check, and why each of the others was dropped, never quoting the model."""
        try:
            reply = msgspec.json.decode(model_reply, type=_Reply)
        except msgspec.DecodeError:
            return [], ["the reply does not follow the reply schema"]
        statements: list[Statement] = []
        reasons_for_dropping: list[str] = []
        for written in reply.statements:
            try:
                statements.append(self._checked(written, speakers, start, end))
            except ValueError as reason:
                reasons_for_dropping.append(str(reason))
        return statements, reasons_for_dropping

    def _checked(
        self, written: _WrittenStatement, speakers: dict[str, Viewer], start: datetime, end: datetime
    ) -> Statement:
        subject = WholeCommunity() if written.viewer is None else _speaker_named(written.viewer, speakers)
        at = self._local_time(written.time)
        if not start.replace(second=0, microsecond=0) <= at <= end:
            raise ValueError("a statement is timed outside this stretch")
        text = written.statement.strip()
        if not text or len(text) > _LONGEST_STATEMENT or "\n" in text:
            raise ValueError("a statement is empty, too long or more than one line")
        return Statement(subject, at, remove_emails_and_long_numbers(text, self.read_system_blocks()))

    def _local_time(self, time: str) -> datetime:
        try:
            return datetime.strptime(time, _TIME_FORMAT).replace(tzinfo=self.timezone)
        except ValueError:
            raise ValueError("a statement has a time that does not exist") from None
