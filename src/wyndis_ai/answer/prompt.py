from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, tzinfo
from itertools import groupby, pairwise

from wyndis_ai.client.stream_watch import StreamState
from wyndis_ai.client.twitch import Stream
from wyndis_ai.core.community import Channel
from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry, join_by_minute
from wyndis_ai.utils.budget import newest_within
from wyndis_ai.utils.escaping import escape_tags


def _split_at[Item](items: list[Item], ends: list[int]) -> list[list[Item]]:
    return [items[start:end] for start, end in pairwise([0, *ends, len(items)])]


@dataclass(frozen=True)
class _Line:
    at: datetime
    text: str


def _speech_line(minute: SpeechEntry, timezone: tzinfo) -> _Line:
    return _Line(minute.at, f"{minute.at.astimezone(timezone):%H:%M} [speech] {minute.text}")


def _render_one_date(channel: Channel, local_date: date, lines: list[_Line]) -> str:
    texts = (escape_tags(line.text) for line in lines)
    opening = f'<chat_and_speech channel="{channel.address}" date="{local_date}">'
    return "\n".join([opening, *texts, "</chat_and_speech>"])


def render_timeline(
    channel: Channel, chat_entries: Sequence[ChatEntry], speech_entries: Sequence[SpeechEntry], timezone: tzinfo
) -> str:
    """A channel's chat lines and one speech line a minute in order of time, a minute's speech before its chat."""
    speech_lines = [_speech_line(minute, timezone) for minute in join_by_minute(speech_entries)]
    chat_lines = [_Line(entry.at, entry.render(timezone)) for entry in chat_entries]
    in_order_of_time = sorted([*speech_lines, *chat_lines], key=lambda line: line.at)
    by_local_date = groupby(in_order_of_time, key=lambda line: line.at.astimezone(timezone).date())
    return "\n".join(_render_one_date(channel, local_date, list(on_date)) for local_date, on_date in by_local_date)


@dataclass(frozen=True)
class EntryCounts:
    chat: int
    speech: int


type BlockEnd = dict[str, EntryCounts]
"""How much of the live chat and speech of each channel, by its name, an earlier question saw."""


@dataclass(frozen=True)
class ChannelContext:
    """What a prompt holds of one channel: its digests, and its live chat and speech."""

    channel: Channel
    speech_digests: list[str]
    chat_digests: list[str]
    chat_entries: list[ChatEntry]
    speech_entries: list[SpeechEntry]

    @property
    def entry_counts(self) -> EntryCounts:
        return EntryCounts(len(self.chat_entries), len(self.speech_entries))


@dataclass(frozen=True)
class Question:
    channel: Channel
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
    system_blocks: list[str]
    timezone: tzinfo
    max_digest_characters: int

    def compose(
        self,
        reference_texts: dict[str, str],
        channels: list[ChannelContext],
        community_notes: str,
        block_ends: list[BlockEnd],
        question: Question,
        stream_states: dict[str, StreamState],
        asker_in_notes: str | None,
    ) -> Prompt:
        """
        system_blocks:
            {instructions}
            ---
            {knowledge text}
            ---
            …
            ---
            {the channels and their local time}
        context_blocks:
            <reference source="{source}">
            {text}
            </reference>
            ---
            …
            ---
            <speech_digests channel="twitch.tv/{login}">
            {YYYY-MM-DD HH:MM} to {[YYYY-MM-DD ]HH:MM}
            {digest}

            …
            </speech_digests>
            ---
            <chat_digests channel="twitch.tv/{login}">
            {YYYY-MM-DD HH:MM} to {[YYYY-MM-DD ]HH:MM}
            {digest}

            …
            </chat_digests>
            ---
            …
            ---
            <community_notes>
            community
            {YYYY-MM-DD HH:MM} {statement}
            …

            viewer {name}
            {YYYY-MM-DD HH:MM} {statement}
            …
            </community_notes>
            ---
            <chat_and_speech channel="twitch.tv/{login}" date="{YYYY-MM-DD}">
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
            Asked in: twitch.tv/{login}
            Stream of twitch.tv/{login}: {offline, unknown, or live since {time}, category {category}, title "{title}"}
            …
            Community notes about the asker: {viewer name, or none}
            <question>
            {asker}: {question}
            </question>
        """
        reference_blocks = self._render_reference_blocks(reference_texts)
        digest_blocks = [
            block
            for context in channels
            for tag, digests in (("speech_digests", context.speech_digests), ("chat_digests", context.chat_digests))
            for block in self._render_digest_blocks(tag, context.channel, digests)
        ]
        notes_blocks = self._render_notes_blocks(community_notes)
        timeline_blocks = self._render_timeline_blocks(channels, block_ends)
        return Prompt(
            system_blocks=self.system_blocks,
            context_blocks=[*reference_blocks, *digest_blocks, *notes_blocks, *timeline_blocks],
            question_block=self._render_question_block(question, channels, stream_states, asker_in_notes),
            trusted_texts=[*self.system_blocks, *reference_texts.values()],
        )

    def _render_reference_blocks(self, reference_texts: dict[str, str]) -> list[str]:
        references = reference_texts.items()
        return [f'<reference source="{source}">\n{escape_tags(text)}\n</reference>' for source, text in references]

    def _render_digest_blocks(self, tag: str, channel: Channel, digests: list[str]) -> list[str]:
        stripped = [digest.strip() for digest in digests]
        kept = [escape_tags(digest) for digest in newest_within(stripped, self.max_digest_characters)]
        return ["\n".join([f'<{tag} channel="{channel.address}">', "\n\n".join(kept), f"</{tag}>"])] if kept else []

    def _render_notes_blocks(self, community_notes: str) -> list[str]:
        return [f"<community_notes>\n{escape_tags(community_notes)}\n</community_notes>"] if community_notes else []

    def _render_timeline_blocks(self, channels: list[ChannelContext], block_ends: list[BlockEnd]) -> list[str]:
        """A block holds what every channel had to add between two questions, one channel after the other."""
        by_channel = [
            self._render_timelines(context, [end[context.channel.name] for end in block_ends]) for context in channels
        ]
        blocks = ("\n".join(filter(None, timelines)) for timelines in zip(*by_channel, strict=True))
        return [block for block in blocks if block]

    def _render_timelines(self, context: ChannelContext, seen: list[EntryCounts]) -> list[str]:
        """One for each block, empty when the channel has nothing in it."""
        chat = _split_at(context.chat_entries, [counts.chat for counts in seen])
        speech = _split_at(context.speech_entries, [counts.speech for counts in seen])
        both_by_block = zip(chat, speech, strict=True)
        return [render_timeline(context.channel, *both, self.timezone) for both in both_by_block]

    def _render_stream(self, channel: Channel, stream_states: dict[str, StreamState]) -> str:
        return f"Stream of {channel.address}: {self._render_stream_state(stream_states[channel.twitch_login])}"

    def _render_stream_state(self, stream_state: StreamState) -> str:
        match stream_state:
            case Stream(title, category, started_at):
                live_since = f"live since {started_at.astimezone(self.timezone):%Y-%m-%d %H:%M}"
                return escape_tags(f'{live_since}, category {category or "none"}, title "{title}"')
            case "offline" | "unknown":
                return stream_state

    def _render_question_block(
        self,
        question: Question,
        channels: list[ChannelContext],
        stream_states: dict[str, StreamState],
        asker_in_notes: str | None,
    ) -> str:
        asked_at = question.asked_at.astimezone(self.timezone)
        notes_heading = f"viewer {asker_in_notes}" if asker_in_notes else "none"
        asked = escape_tags(f"{question.asker.display_name}: {question.text}")
        streams = "\n".join(self._render_stream(context.channel, stream_states) for context in channels)
        return (
            f"Current time: {asked_at:%Y-%m-%d %H:%M:%S %Z}\n"
            f"Asked in: {question.channel.address}\n"
            f"{streams}\n"
            f"Community notes about the asker: {notes_heading}\n"
            f"<question>\n{asked}\n</question>"
        )
