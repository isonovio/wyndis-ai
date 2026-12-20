import logging
import re
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Literal, cast

from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.notes.store import Notes
from wyndis_ai.redaction import remove_emails_and_long_numbers
from wyndis_ai.tags import escape_tags

type _Kind = Literal["topic", "viewer"]

_LOG = logging.getLogger(__name__)
_REQUEST = "Write the new statements for the notes."
_NOTHING_TO_KEEP = "NOTHING"
_REPLY_LINE = re.compile(
    r"(?P<kind>topic|viewer) (?P<name>.+?) \| (?P<time>\d{4}-\d{2}-\d{2} \d{2}:\d{2}) \| (?P<text>.+)"
)
_LONGEST_STATEMENT = 300


@dataclass(frozen=True)
class _ReplyLine:
    kind: _Kind
    name: str
    at: datetime
    text: str


def _heading(kind: _Kind, name: str) -> str:
    return f"{kind} {name}"


def _topic_named(name: str) -> Topic:
    try:
        return Topic(name)
    except ValueError:
        raise ValueError("a statement names a topic in a form that cannot be a file name") from None


def _speaker_named(name: str, speakers: dict[str, Viewer]) -> Viewer:
    speakers_by_folded_name = {chat_name.casefold(): viewer for chat_name, viewer in speakers.items()}
    if name.casefold() not in speakers_by_folded_name:
        raise ValueError("a statement is about a viewer who did not write in this stretch")
    return speakers_by_folded_name[name.casefold()]


def _subject_of(line: _ReplyLine, speakers: dict[str, Viewer]) -> Subject:
    match line.kind:
        case "topic":
            return _topic_named(line.name)
        case "viewer":
            return _speaker_named(line.name, speakers)


@dataclass(frozen=True)
class StatementExtractor:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo

    @property
    def system_blocks(self) -> list[str]:
        return [self.instructions, *self.knowledge]

    def compose_request(self, notes: Notes, speakers: dict[str, Viewer], chat_block: str) -> str:
        about_topics = [(_heading("topic", topic.name), notes.read(topic)) for topic in notes.topics()]
        about_speakers = [(_heading("viewer", chat_name), notes.read(viewer)) for chat_name, viewer in speakers.items()]
        known = "\n\n".join(f"{heading}\n{text}" for heading, text in (*about_topics, *about_speakers) if text)
        return f"<notes>\n{escape_tags(known)}\n</notes>\n{chat_block}\n{_REQUEST}"

    def parse_statements(
        self, model_reply: str, speakers: dict[str, Viewer], start: datetime, end: datetime
    ) -> list[Statement]:
        if model_reply.strip().strip(".").upper() == _NOTHING_TO_KEEP:
            return []
        statements: list[Statement] = []
        for text_line in filter(None, map(str.strip, model_reply.splitlines())):
            try:
                statements.append(self._checked(self._read(text_line), speakers, start, end))
            except ValueError as reason:
                _LOG.warning("dropped a statement: %s", reason)
        return statements

    def _read(self, text_line: str) -> _ReplyLine:
        found = _REPLY_LINE.fullmatch(text_line)
        if not found:
            raise ValueError("a line is not in the expected format")
        at = self._local_time(found["time"])
        return _ReplyLine(cast(_Kind, found["kind"]), found["name"], at, found["text"].strip())

    def _checked(self, line: _ReplyLine, speakers: dict[str, Viewer], start: datetime, end: datetime) -> Statement:
        subject = _subject_of(line, speakers)
        if not start.replace(second=0, microsecond=0) <= line.at <= end:
            raise ValueError("a statement is timed outside this stretch")
        if len(line.text) > _LONGEST_STATEMENT:
            raise ValueError("a statement is too long")
        return Statement(subject, line.at, remove_emails_and_long_numbers(line.text, self.system_blocks))

    def _local_time(self, time: str) -> datetime:
        try:
            return datetime.strptime(time, "%Y-%m-%d %H:%M").replace(tzinfo=self.timezone)
        except ValueError:
            raise ValueError("a statement has a time that does not exist") from None
