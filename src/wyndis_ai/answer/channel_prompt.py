from dataclasses import dataclass, field
from pathlib import Path

from wyndis_ai.answer.community_notes import render_community_notes
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import Prompt, PromptComposer, Question
from wyndis_ai.channel import Channel
from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.notes.store import Notes
from wyndis_ai.web_mirror.store import WebMirror


@dataclass
class ChannelPromptComposer:
    config: AnswerConfig
    channel: Channel
    segments: Segments[ChatMessage]
    notes: Notes
    web_mirror: WebMirror
    _first_live_segment: list[Segment[ChatMessage]] = field(
        default_factory=list[Segment[ChatMessage]], init=False, repr=False
    )
    _chat_block_ends: list[int] = field(default_factory=list[int], init=False, repr=False)

    def compose(self, question: Question) -> Prompt:
        live_segments = self.segments.live_segments(question.asked_at)
        chat_messages = [message for segment in live_segments for message in segment.entries(question.asked_at)]
        self._forget_chat_block_ends_unless_first_is(live_segments[:1])
        prompt = self._read_fixed_parts().compose(
            web_page_texts={url: self.web_mirror.read(url) for url in self.channel.web_pages},
            chat_digests=self.segments.digest_entries(),
            community_notes=render_community_notes(self.notes),
            chat_messages=chat_messages,
            chat_block_ends=self._chat_block_ends,
            question=question,
        )
        self._end_chat_block_at(len(chat_messages))
        return prompt

    def _read_fixed_parts(self) -> PromptComposer:
        return PromptComposer(
            instructions=Path(self.config.instructions_file).read_text("utf-8").strip(),
            knowledge=self.channel.read_knowledge(),
            timezone=self.channel.zone_info,
            max_digest_characters=self.config.max_digest_characters,
        )

    def _forget_chat_block_ends_unless_first_is(self, first_live_segment: list[Segment[ChatMessage]]) -> None:
        if first_live_segment != self._first_live_segment:
            self._first_live_segment = first_live_segment
            self._chat_block_ends = []

    def _end_chat_block_at(self, chat_message_count: int) -> None:
        last_end = self._chat_block_ends[-1] if self._chat_block_ends else 0
        if chat_message_count > last_end:
            self._chat_block_ends.append(chat_message_count)
