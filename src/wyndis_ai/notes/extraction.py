import logging
import re
from dataclasses import dataclass
from datetime import datetime, tzinfo

from wyndis_ai.notes.statements import Statement, Subject, Topic, Viewer
from wyndis_ai.notes.store import Notes
from wyndis_ai.redaction import remove_emails_and_long_numbers
from wyndis_ai.tags import escape_tags

_LOG = logging.getLogger(__name__)
_REQUEST = "Write the new statements for the notes."
_NOTHING_TO_KEEP = "NOTHING"
_STATEMENT_LINE = re.compile(r"(viewer|topic) (.+?) \| (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) \| (.+)")
_LONGEST_STATEMENT = 300


def _subject_named(kind: str, name: str, speakers: dict[str, Viewer]) -> Subject:
    if kind == "topic":
        try:
            return Topic(name)
        except ValueError:
            raise ValueError("a statement names a topic in a form that cannot be a file name") from None
    viewers_by_folded_name = {chat_name.casefold(): viewer for chat_name, viewer in speakers.items()}
    if name.casefold() not in viewers_by_folded_name:
        raise ValueError("a statement is about a viewer who did not write in this stretch")
    return viewers_by_folded_name[name.casefold()]


@dataclass(frozen=True)
class StatementExtractor:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo

    @property
    def system_blocks(self) -> list[str]:
        return [self.instructions, *self.knowledge]

    def compose_request(self, notes: Notes, speakers: dict[str, Viewer], chat_block: str) -> str:
        about_topics = [(f"topic {topic.name}", notes.read(topic)) for topic in notes.topics()]
        about_speakers = [(f"viewer {chat_name}", notes.read(viewer)) for chat_name, viewer in speakers.items()]
        known = "\n\n".join(f"{heading}\n{text}" for heading, text in (*about_topics, *about_speakers) if text)
        return f"<notes>\n{escape_tags(known)}\n</notes>\n{chat_block}\n{_REQUEST}"

    def parse_statements(
        self, model_reply: str, speakers: dict[str, Viewer], start: datetime, end: datetime
    ) -> list[Statement]:
        if model_reply.strip().strip(".").upper() == _NOTHING_TO_KEEP:
            return []
        statements: list[Statement] = []
        for line in filter(None, map(str.strip, model_reply.splitlines())):
            try:
                statements.append(self._parse_one(line, speakers, start, end))
            except ValueError as reason:
                _LOG.warning("dropped a statement: %s", reason)
        return statements

    def _parse_one(self, line: str, speakers: dict[str, Viewer], start: datetime, end: datetime) -> Statement:
        found = _STATEMENT_LINE.fullmatch(line)
        if not found:
            raise ValueError("a line is not in the expected format")
        kind, name, time, text = found.groups()
        subject = _subject_named(kind, name, speakers)
        at = self._local_time(time)
        if not start.replace(second=0, microsecond=0) <= at <= end:
            raise ValueError("a statement is timed outside this stretch")
        if len(text) > _LONGEST_STATEMENT:
            raise ValueError("a statement is too long")
        return Statement(subject, at, remove_emails_and_long_numbers(text.strip(), self.system_blocks))

    def _local_time(self, time: str) -> datetime:
        try:
            return datetime.strptime(time, "%Y-%m-%d %H:%M").replace(tzinfo=self.timezone)
        except ValueError:
            raise ValueError("a statement has a time that does not exist") from None
