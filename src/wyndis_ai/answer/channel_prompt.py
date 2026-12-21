from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol

from wyndis_ai.answer.community_notes import render_community_notes
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import BlockEnd, Prompt, PromptComposer, Question
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.segments import Segment, Segments, Timestamped
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatMessage
from wyndis_ai.records.speech import SpeechEntry


class WebPageCopies(Protocol):
    def read(self, url: str) -> str:
        """The text of the newest copy of the page at this address, empty when there is none."""
        ...


def _entries_of[Entry: Timestamped](segments: list[Segment[Entry]], until: datetime) -> list[Entry]:
    return [entry for segment in segments for entry in segment.entries(until)]


@dataclass
class ChannelPromptComposer:
    config: AnswerConfig
    channel: Channel
    chat_segments: Segments[ChatMessage]
    speech_segments: Segments[SpeechEntry]
    notes: Notes
    web_pages: WebPageCopies
    _first_live_files: list[Path] = field(default_factory=list[Path], init=False, repr=False)
    _block_ends: list[BlockEnd] = field(default_factory=list[BlockEnd], init=False, repr=False)

    def compose(self, question: Question) -> Prompt:
        live_chat = self.chat_segments.live_segments(question.asked_at)
        live_speech = self.speech_segments.live_segments(question.asked_at)
        chat_messages = _entries_of(live_chat, question.asked_at)
        speech_entries = _entries_of(live_speech, question.asked_at)
        self._forget_block_ends_unless_first_live_files_are(
            [*(segment.file for segment in live_chat[:1]), *(segment.file for segment in live_speech[:1])]
        )
        prompt = self._read_fixed_parts().compose(
            web_page_texts={url: self.web_pages.read(url) for url in self.channel.web_pages},
            speech_digests=self.speech_segments.digest_entries(),
            chat_digests=self.chat_segments.digest_entries(),
            community_notes=render_community_notes(self.notes),
            chat_messages=chat_messages,
            speech_entries=speech_entries,
            block_ends=self._block_ends,
            question=question,
        )
        self._end_block_at(BlockEnd(len(chat_messages), len(speech_entries)))
        return prompt

    def _read_fixed_parts(self) -> PromptComposer:
        return PromptComposer(
            instructions=Path(self.config.instructions_file).read_text("utf-8").strip(),
            knowledge=self.channel.read_knowledge(),
            timezone=self.channel.zone_info,
            max_digest_characters=self.config.max_digest_characters,
        )

    def _forget_block_ends_unless_first_live_files_are(self, first_live_files: list[Path]) -> None:
        if first_live_files != self._first_live_files:
            self._first_live_files = first_live_files
            self._block_ends = []

    def _end_block_at(self, end: BlockEnd) -> None:
        if end != (self._block_ends[-1] if self._block_ends else BlockEnd(0, 0)):
            self._block_ends.append(end)
