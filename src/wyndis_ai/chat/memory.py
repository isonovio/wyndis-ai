import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from wyndis_ai.chat.messages import ChatMessage, render_chat_block
from wyndis_ai.chat.viewers import viewers_by_chat_name
from wyndis_ai.client.claude import Claude
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.notes.extraction import StatementExtractor
from wyndis_ai.notes.statements import Statement, Viewer
from wyndis_ai.notes.store import Notes

_LOG = logging.getLogger(__name__)
_DIGEST_REQUEST = "Write the digest of the chat above."


@dataclass(frozen=True)
class ChatMemory:
    segments: Segments[ChatMessage]
    notes: Notes
    claude: Claude
    digest_composer: DigestComposer
    statement_extractor: StatementExtractor

    async def remember(self, segment: Segment[ChatMessage]) -> None:
        """Files the segment's digest entry and its statements for the notes, then marks it as digested."""
        chat_messages = segment.entries(datetime.now(UTC))
        entry, statements = await self._digest_and_statements_of(chat_messages) if chat_messages else ("", [])
        self.notes.append(statements)
        self.segments.record_digest_of(segment, entry)

    async def _digest_and_statements_of(self, chat_messages: list[ChatMessage]) -> tuple[str, list[Statement]]:
        speakers = viewers_by_chat_name(chat_messages)
        self.notes.record_names(speakers.values(), chat_messages[0].at)
        return await self._digest(chat_messages), await self._extract_statements(chat_messages, speakers)

    async def _digest(self, chat_messages: list[ChatMessage]) -> str:
        composer = self.digest_composer
        request = f"{render_chat_block(chat_messages, composer.timezone)}\n{_DIGEST_REQUEST}"
        reply = await self._ask(composer.system_blocks, request)
        return composer.compose_digest(chat_messages, reply)

    async def _extract_statements(
        self, chat_messages: list[ChatMessage], speakers: dict[str, Viewer]
    ) -> list[Statement]:
        extractor = self.statement_extractor
        chat_block = render_chat_block(chat_messages, extractor.timezone)
        request = extractor.compose_request(self.notes, speakers, chat_block)
        reply = await self._ask(extractor.system_blocks, request, extractor.reply_schema)
        return extractor.parse_statements(reply, speakers, chat_messages[0].at, chat_messages[-1].at)

    async def _ask(self, system_blocks: list[str], request: str, reply_schema: dict[str, object] | None = None) -> str:
        response = await self.claude.send_message(
            system_blocks=system_blocks, cached_user_blocks=[], uncached_user_block=request, reply_schema=reply_schema
        )
        if response.stop_reason != "end_turn":
            _LOG.warning("%s: a reply ended with %s", self.segments.root.name, response.stop_reason)
        return response.text
