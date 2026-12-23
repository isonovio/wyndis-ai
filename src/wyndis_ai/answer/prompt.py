from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from itertools import groupby, pairwise

from wyndis_ai.client.stream_watch import StreamState
from wyndis_ai.client.twitch import Stream
from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry, join_by_minute
from wyndis_ai.utils.escaping import escape_tags


def _newest_within(texts: list[str], max_characters: int) -> list[str]:
    kept: list[str] = []
    for text in reversed(texts):
        if sum(map(len, kept)) + len(text) > max_characters:
            break
        kept.insert(0, text)
    return kept


def _split_at[Item](items: list[Item], ends: list[int]) -> list[list[Item]]:
    return [items[start:end] for start, end in pairwise([0, *ends, len(items)])]


@dataclass(frozen=True)
class _Line:
    at: datetime
    text: str


def _speech_line(minute: SpeechEntry, timezone: tzinfo) -> _Line:
    return _Line(minute.at, f"{minute.at.astimezone(timezone):%H:%M} [speech] {minute.text}")


def _render_one_date(local_date: date, lines: list[_Line]) -> str:
    texts = (escape_tags(line.text) for line in lines)
    return "\n".join([f'<chat_and_speech date="{local_date}">', *texts, "</chat_and_speech>"])


def render_timeline_block(
    chat_entries: Sequence[ChatEntry], speech_entries: Sequence[SpeechEntry], timezone: tzinfo
) -> str:
    """Chat lines and one speech line a minute in order of time, a minute's speech before its chat."""
    speech_lines = [_speech_line(minute, timezone) for minute in join_by_minute(speech_entries)]
    chat_lines = [_Line(entry.at, entry.render(timezone)) for entry in chat_entries]
    in_order_of_time = sorted([*speech_lines, *chat_lines], key=lambda line: line.at)
    by_local_date = groupby(in_order_of_time, key=lambda line: line.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(local_date, list(on_date)) for local_date, on_date in by_local_date)


@dataclass(frozen=True)
class BlockEnd:
    """How much of the live chat and speech an earlier question saw."""

    chat_entry_count: int
    speech_entry_count: int


@dataclass(frozen=True)
class Question:
    asker: TwitchUser
    text: str
    asked_at: datetime


@dataclass(frozen=True)
class Prompt:
    system_blocks: list[str]
    context_blocks: list[str]
    question_block: str
    trusted_texts: list[str]


@dataclass(frozen=True)
class PromptComposer:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo
    max_digest_characters: int

    def compose(
        self,
        reference_texts: dict[str, str],
        speech_digests: list[str],
        chat_digests: list[str],
        community_notes: str,
        chat_entries: list[ChatEntry],
        speech_entries: list[SpeechEntry],
        block_ends: list[BlockEnd],
        question: Question,
        stream_state: StreamState,
        asker_in_notes: str | None,
    ) -> Prompt:
        """
        system_blocks:
            {instructions}
            ---
            {knowledge text}
            ---
            …
        context_blocks:
            <reference source="{source}">
            {text}
            </reference>
            ---
            …
            ---
            <speech_digests>
            {YYYY-MM-DD HH:MM} to {[YYYY-MM-DD ]HH:MM}
            {digest}

            …
            </speech_digests>
            ---
            <chat_digests>
            {YYYY-MM-DD HH:MM} to {[YYYY-MM-DD ]HH:MM}
            {digest}

            …
            </chat_digests>
            ---
            <community_notes>
            topic {topic}
            {YYYY-MM-DD HH:MM} {statement}
            …

            viewer {name}
            {YYYY-MM-DD HH:MM} {statement}
            …
            </community_notes>
            ---
            <chat_and_speech date="{YYYY-MM-DD}">
            {HH:MM} [speech] {speech}
            {HH:MM:SS} {display name}: {message}
            {HH:MM:SS} [removed by a moderator] {which messages}
            …
            </chat_and_speech>
            …
            ---
            …
        question_block:
            Current time: {YYYY-MM-DD HH:MM:SS TZ}
            Stream: {offline, unknown, or live since YYYY-MM-DD HH:MM, category {category}, title "{title}"}
            Community notes about the asker: {viewer name, or none}
            <question>
            {asker}: {question}
            </question>
        """
        system_blocks = [self.instructions, *self.knowledge]
        reference_blocks = self._render_reference_blocks(reference_texts)
        speech_digest_blocks = self._render_digest_blocks("speech_digests", speech_digests)
        chat_digest_blocks = self._render_digest_blocks("chat_digests", chat_digests)
        notes_blocks = self._render_notes_blocks(community_notes)
        timeline_blocks = self._render_timeline_blocks(chat_entries, speech_entries, block_ends)
        return Prompt(
            system_blocks=system_blocks,
            context_blocks=[
                *reference_blocks,
                *speech_digest_blocks,
                *chat_digest_blocks,
                *notes_blocks,
                *timeline_blocks,
            ],
            question_block=self._render_question_block(question, stream_state, asker_in_notes),
            trusted_texts=[*system_blocks, *reference_texts.values()],
        )

    def _render_reference_blocks(self, reference_texts: dict[str, str]) -> list[str]:
        references = reference_texts.items()
        return [f'<reference source="{source}">\n{escape_tags(text)}\n</reference>' for source, text in references]

    def _render_digest_blocks(self, tag: str, digests: list[str]) -> list[str]:
        stripped = [digest.strip() for digest in digests]
        kept = [escape_tags(digest) for digest in _newest_within(stripped, self.max_digest_characters)]
        return ["\n".join([f"<{tag}>", "\n\n".join(kept), f"</{tag}>"])] if kept else []

    def _render_notes_blocks(self, community_notes: str) -> list[str]:
        return [f"<community_notes>\n{escape_tags(community_notes)}\n</community_notes>"] if community_notes else []

    def _render_timeline_blocks(
        self, chat_entries: list[ChatEntry], speech_entries: list[SpeechEntry], block_ends: list[BlockEnd]
    ) -> list[str]:
        chat_blocks = _split_at(chat_entries, [end.chat_entry_count for end in block_ends])
        speech_blocks = _split_at(speech_entries, [end.speech_entry_count for end in block_ends])
        both_by_block = zip(chat_blocks, speech_blocks, strict=True)
        blocks = (render_timeline_block(chat, speech, self.timezone) for chat, speech in both_by_block)
        return [block for block in blocks if block]

    def _render_stream_state(self, stream_state: StreamState) -> str:
        match stream_state:
            case Stream(title, category, started_at):
                live_since = f"live since {started_at.astimezone(self.timezone):%Y-%m-%d %H:%M}"
                return escape_tags(f'{live_since}, category {category or "none"}, title "{title}"')
            case "offline" | "unknown":
                return stream_state

    def _render_question_block(self, question: Question, stream_state: StreamState, asker_in_notes: str | None) -> str:
        asked_at = question.asked_at.astimezone(self.timezone)
        notes_heading = f"viewer {asker_in_notes}" if asker_in_notes else "none"
        asked = escape_tags(f"{question.asker.display_name}: {question.text}")
        return (
            f"Current time: {asked_at:%Y-%m-%d %H:%M:%S %Z}\n"
            f"Stream: {self._render_stream_state(stream_state)}\n"
            f"Community notes about the asker: {notes_heading}\n"
            f"<question>\n{asked}\n</question>"
        )
