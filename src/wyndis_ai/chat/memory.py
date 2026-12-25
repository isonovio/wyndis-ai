import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from wyndis_ai.chat.prompt import StatementExtractor, digest_request
from wyndis_ai.chat.viewers import viewers_by_chat_name
from wyndis_ai.client.claude import Claude
from wyndis_ai.journal.digest import DigestWriter
from wyndis_ai.journal.request import ask_about_segment
from wyndis_ai.journal.segments import Segment
from wyndis_ai.notes.statements import Statement, Viewer
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry, ChatMessage, without_removed

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatMemory:
    notes: Notes
    digest_writer: DigestWriter
    claude_for_notes: Claude
    statement_extractor: StatementExtractor

    async def remember(self, segment: Segment[ChatEntry]) -> str:
        """Files the segment's statements in the notes and returns its digest entry; a Claude failure files
        nothing and raises `NotRememberedYet`."""
        chat_messages = without_removed(segment.entries(datetime.now(UTC)))
        if not chat_messages:
            return ""
        speakers = viewers_by_chat_name(chat_messages)
        self.notes.record_names(speakers.values(), chat_messages[0].at)
        request = digest_request(chat_messages, self.digest_writer.timezone)
        digest_entry = await self.digest_writer.write_digest(segment.file, chat_messages, request)
        async with self.notes.update_lock:
            self.notes.append(await self._extract_statements(segment.file, chat_messages, speakers))
        return digest_entry

    async def _extract_statements(
        self, segment_file: Path, chat_messages: list[ChatMessage], speakers: dict[str, Viewer]
    ) -> list[Statement]:
        extractor = self.statement_extractor
        request = extractor.compose_request(self.notes, speakers, chat_messages)
        reply = await ask_about_segment(
            self.claude_for_notes, segment_file, extractor.read_system_blocks(), request, extractor.reply_schema
        )
        start, end = chat_messages[0].at, chat_messages[-1].at
        statements, reasons_for_dropping = extractor.parse_statements(reply, speakers, start, end)
        for reason in reasons_for_dropping:
            _LOG.warning("%s: not filed: %s", segment_file, reason)
        return statements
