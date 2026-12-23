from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import BlockEnd, Prompt, PromptComposer, Question
from wyndis_ai.client.stream_watch import StreamState
from wyndis_ai.core.channel import Channel
from wyndis_ai.journal.segments import Segment, Segments, Timestamped
from wyndis_ai.notes.prompt import render_notes
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.sources.reader import Sources


def _entries_of[Entry: Timestamped](segments: list[Segment[Entry]], until: datetime) -> list[Entry]:
    return [entry for segment in segments for entry in segment.entries(until)]


@dataclass
class ChannelPromptComposer:
    config: AnswerConfig
    channel: Channel
    chat_segments: Segments[ChatEntry]
    speech_segments: Segments[SpeechEntry]
    notes: Notes
    sources: Sources
    _first_live_files: list[Path] = field(default_factory=list[Path], init=False, repr=False)
    _block_ends: list[BlockEnd] = field(default_factory=list[BlockEnd], init=False, repr=False)

    def compose(self, question: Question, stream_state: StreamState) -> Prompt:
        live_chat = self.chat_segments.live_segments(question.asked_at)
        live_speech = self.speech_segments.live_segments(question.asked_at)
        chat_entries = _entries_of(live_chat, question.asked_at)
        speech_entries = _entries_of(live_speech, question.asked_at)
        self._forget_block_ends_unless_first_live_files_are(
            [*(segment.file for segment in live_chat[:1]), *(segment.file for segment in live_speech[:1])]
        )
        viewers = {viewer.name: viewer for viewer in self.notes.viewers()}
        asker_in_notes = next((name for name, viewer in viewers.items() if viewer.id == question.asker.id), None)
        prompt = self._read_fixed_parts().compose(
            reference_texts=self.sources.read(self.channel.reference_files),
            speech_digests=self.speech_segments.digest_entries(),
            chat_digests=self.chat_segments.digest_entries(),
            community_notes=render_notes(self.notes, viewers),
            chat_entries=chat_entries,
            speech_entries=speech_entries,
            block_ends=self._block_ends,
            question=question,
            stream_state=stream_state,
            asker_in_notes=asker_in_notes,
        )
        self._end_block_at(BlockEnd(len(chat_entries), len(speech_entries)))
        return prompt

    def _read_fixed_parts(self) -> PromptComposer:
        return PromptComposer(
            instructions=Path(self.config.instructions_file).read_text("utf-8").strip(),
            knowledge=self.sources.texts(self.channel.knowledge_files),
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
