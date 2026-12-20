import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from wyndis_ai.chat.digest import DigestComposer
from wyndis_ai.chat.messages import ChatMessage, render_chat_block
from wyndis_ai.chat.segments import Segment, Segments
from wyndis_ai.client.claude import Claude
from wyndis_ai.notes.extraction import StatementExtractor
from wyndis_ai.notes.statements import Statement, Viewer
from wyndis_ai.notes.store import Notes

_LOG = logging.getLogger(__name__)


def _viewers_by_chat_name(chat_messages: list[ChatMessage]) -> dict[str, Viewer]:
    viewers: dict[str, Viewer] = {}
    for author in (message.author for message in chat_messages):
        try:
            viewers.setdefault(author.display_name, Viewer(author.id, author.name))
        except ValueError:
            _LOG.warning("no notes for an author whose id or login is not in Twitch's form")
    return viewers


@dataclass(frozen=True)
class ChatMemory:
    segments: Segments
    notes: Notes
    claude: Claude
    digest_composer: DigestComposer
    statement_extractor: StatementExtractor

    async def remember(self, segment: Segment) -> None:
        """Files the segment's digest entry and its statements for the notes, then marks it as digested."""
        chat_messages = segment.chat_messages(datetime.now(UTC))
        entry, statements = await self._digest_and_statements_of(chat_messages) if chat_messages else ("", [])
        self.notes.append(statements)
        self.segments.record_digest_of(segment, entry)

    async def _digest_and_statements_of(self, chat_messages: list[ChatMessage]) -> tuple[str, list[Statement]]:
        speakers = _viewers_by_chat_name(chat_messages)
        self.notes.record_names(speakers.values(), chat_messages[0].at)
        return await self._digest(chat_messages), await self._extract_statements(chat_messages, speakers)

    async def _digest(self, chat_messages: list[ChatMessage]) -> str:
        reply = await self._ask(self.digest_composer.system_blocks, self.digest_composer.compose_request(chat_messages))
        return self.digest_composer.compose_digest(chat_messages, reply)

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
