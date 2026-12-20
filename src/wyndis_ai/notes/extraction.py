import logging
import re
from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import cast

from wyndis_ai.notes.statements import Statement, Subject, SubjectKind
from wyndis_ai.redaction import remove_emails_and_long_numbers
from wyndis_ai.tags import escape_tags

_LOG = logging.getLogger(__name__)
_REQUEST = "Write the new statements for the notes."
_NOTHING_TO_KEEP = "NOTHING"
_STATEMENT_LINE = re.compile(r"(viewer|topic) (\S+) \| (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) \| (.+)")
_LONGEST_STATEMENT = 300


@dataclass(frozen=True)
class StatementExtractor:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo

    @property
    def system_blocks(self) -> list[str]:
        return [self.instructions, *self.knowledge]

    def compose_request(self, existing_notes: str, chat_block: str) -> str:
        return f"<notes>\n{escape_tags(existing_notes)}\n</notes>\n{chat_block}\n{_REQUEST}"

    def parse_statements(self, model_reply: str, speakers: set[str], start: datetime, end: datetime) -> list[Statement]:
        if model_reply.strip().strip(".").upper() == _NOTHING_TO_KEEP:
            return []
        statements: list[Statement] = []
        for line in filter(None, map(str.strip, model_reply.splitlines())):
            try:
                statements.append(self._parse_one(line, speakers, start, end))
            except ValueError as reason:
                _LOG.warning("dropped a statement: %s", reason)
        return statements

    def _parse_one(self, line: str, speakers: set[str], start: datetime, end: datetime) -> Statement:
        found = _STATEMENT_LINE.fullmatch(line)
        if not found:
            raise ValueError("a line is not in the expected format")
        kind, name, time, text = found.groups()
        subject = Subject(cast(SubjectKind, kind), name.lower())
        if subject.kind == "viewer" and subject.name not in speakers:
            raise ValueError(f"{subject} did not speak in this stretch")
        at = datetime.strptime(time, "%Y-%m-%d %H:%M").replace(tzinfo=self.timezone)
        if not start.replace(second=0, microsecond=0) <= at <= end:
            raise ValueError(f"the time of a statement about {subject} is outside this stretch")
        if len(text) > _LONGEST_STATEMENT:
            raise ValueError(f"a statement about {subject} is too long")
        return Statement(subject, at, remove_emails_and_long_numbers(text.strip(), self.system_blocks))
