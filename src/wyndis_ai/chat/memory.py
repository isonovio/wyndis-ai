import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from wyndis_ai.chat.prompt import StatementExtractor, digest_request
from wyndis_ai.chat.viewers import viewers_by_chat_name
from wyndis_ai.client.claude import Claude, ClaudeError
from wyndis_ai.journal.consolidation import NotRememberedYet
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segment
from wyndis_ai.notes.statements import Statement, Viewer
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry, ChatMessage, without_removed

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChatMemory:
    notes: Notes
    claude_for_digests: Claude
    digest_composer: DigestComposer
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
        digest_entry = await self._digest(segment.file, chat_messages)
        async with self.notes.update_lock:
            self.notes.append(await self._extract_statements(segment.file, chat_messages, speakers))
        return digest_entry

    async def _digest(self, segment_file: Path, chat_messages: list[ChatMessage]) -> str:
        composer = self.digest_composer
        request = digest_request(chat_messages, composer.timezone)
        reply = await self._ask(self.claude_for_digests, segment_file, composer.read_system_blocks(), request)
        return composer.compose_digest(chat_messages, reply)

    async def _extract_statements(
        self, segment_file: Path, chat_messages: list[ChatMessage], speakers: dict[str, Viewer]
    ) -> list[Statement]:
        extractor = self.statement_extractor
        request = extractor.compose_request(self.notes, speakers, chat_messages)
        reply = await self._ask(
            self.claude_for_notes, segment_file, extractor.read_system_blocks(), request, extractor.reply_schema
        )
        start, end = chat_messages[0].at, chat_messages[-1].at
        statements, reasons_for_dropping = extractor.parse_statements(reply, speakers, start, end)
        for reason in reasons_for_dropping:
            _LOG.warning("%s: not filed: %s", segment_file, reason)
        return statements

    async def _ask(
        self,
        claude: Claude,
        segment_file: Path,
        system_blocks: list[str],
        request: str,
        reply_schema: dict[str, object] | None = None,
    ) -> str:
        try:
            response = await claude.send_message(
                system_blocks=system_blocks,
                cached_user_blocks=[],
                uncached_user_block=request,
                reply_schema=reply_schema,
            )
        except ClaudeError as error:
            raise NotRememberedYet(str(error)) from error
        if response.stop_reason != "end_turn":
            _LOG.warning("%s: a reply ended with %s", segment_file, response.stop_reason)
        return response.text
