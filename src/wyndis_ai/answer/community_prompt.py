from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import BlockEnd, ChannelContext, Prompt, PromptComposer, Question
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.segments import Segment, Segments, Timestamped
from wyndis_ai.notes.prompt import render_notes
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.sources.reader import Sources
from wyndis_ai.streams.watch import StreamState


def _entries_of[Entry: Timestamped](segments: list[Segment[Entry]], until: datetime) -> list[Entry]:
    return [entry for segment in segments for entry in segment.entries(until)]


@dataclass(frozen=True)
class ChannelSegments:
    channel: Channel
    chat: Segments[ChatEntry]
    speech: Segments[SpeechEntry]


@dataclass
class CommunityPromptComposer:
    """Composes the prompts of a community, whose cached part is the same whichever channel a question comes from."""

    config: AnswerConfig
    community: Community
    channel_segments: list[ChannelSegments]
    notes: Notes
    sources: Sources
    _first_live_files: list[Path] = field(default_factory=list[Path], init=False, repr=False)
    _block_ends: list[BlockEnd] = field(default_factory=list[BlockEnd], init=False, repr=False)

    def compose(self, question: Question, stream_states: dict[str, StreamState]) -> Prompt:
        """`stream_states` has the state of every channel of the community by its name."""
        channels: list[ChannelContext] = []
        first_live_files: list[Path] = []
        for segments in self.channel_segments:
            live_chat = segments.chat.live_segments(question.asked_at)
            live_speech = segments.speech.live_segments(question.asked_at)
            first_live_files += [segment.file for segment in (*live_chat[:1], *live_speech[:1])]
            channels.append(
                ChannelContext(
                    channel=segments.channel,
                    stream_state=stream_states[segments.channel.name],
                    speech_digests=segments.speech.digest_entries(),
                    chat_digests=segments.chat.digest_entries(),
                    chat_entries=_entries_of(live_chat, question.asked_at),
                    speech_entries=_entries_of(live_speech, question.asked_at),
                )
            )
        self._forget_block_ends_unless_first_live_files_are(first_live_files)
        viewers = {viewer.name: viewer for viewer in self.notes.viewers()}
        asker_in_notes = next((name for name, viewer in viewers.items() if viewer.id == question.asker.id), None)
        prompt = self._read_fixed_parts().compose(
            reference_texts=self.sources.read(self.community.reference_files),
            channels=channels,
            community_notes=render_notes(self.notes, viewers),
            block_ends=self._block_ends,
            question=question,
            asker_in_notes=asker_in_notes,
        )
        self._end_block_at({context.channel.name: context.entry_counts for context in channels})
        return prompt

    def _read_fixed_parts(self) -> PromptComposer:
        return PromptComposer(
            system_blocks=self.sources.system_blocks_of_community(self.config.instructions_file, self.community),
            timezone=self.community.zone_info,
            max_digest_characters=self.config.max_digest_characters,
        )

    def _forget_block_ends_unless_first_live_files_are(self, first_live_files: list[Path]) -> None:
        if first_live_files != self._first_live_files:
            self._first_live_files = first_live_files
            self._block_ends = []

    def _end_block_at(self, end: BlockEnd) -> None:
        if end not in self._block_ends[-1:]:
            self._block_ends.append(end)
