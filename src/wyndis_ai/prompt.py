from dataclasses import dataclass
from datetime import datetime, tzinfo
from itertools import pairwise

from wyndis_ai.records import ChatMessage


def _escape_tags(text: str) -> str:
    return text.replace("<", "&lt;")


def _newest_within(texts: list[str], max_characters: int) -> list[str]:
    kept: list[str] = []
    for text in reversed(texts):
        if sum(map(len, kept)) + len(text) > max_characters:
            break
        kept.insert(0, text)
    return kept


@dataclass(frozen=True)
class Question:
    asker: str
    text: str
    asked_at: datetime


@dataclass(frozen=True)
class Prompt:
    system_blocks: list[str]
    context_blocks: list[str]
    question_block: str


@dataclass(frozen=True)
class PromptComposer:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo
    max_digest_characters: int

    def compose(
        self, chat_digests: list[str], chat_messages: list[ChatMessage], chat_block_ends: list[int], question: Question
    ) -> Prompt:
        digest_blocks = self._render_digest_blocks(chat_digests)
        chat_blocks = self._render_chat_blocks(chat_messages, chat_block_ends)
        return Prompt(
            system_blocks=[self.instructions, *self.knowledge],
            context_blocks=[*digest_blocks, *chat_blocks],
            question_block=self._render_question_block(question),
        )

    def _render_digest_blocks(self, chat_digests: list[str]) -> list[str]:
        stripped = [digest.strip() for digest in chat_digests]
        kept = [_escape_tags(digest) for digest in _newest_within(stripped, self.max_digest_characters)]
        return ["\n".join(["<chat_digests>", "\n\n".join(kept), "</chat_digests>"])] if kept else []

    def _render_chat_blocks(self, chat_messages: list[ChatMessage], chat_block_ends: list[int]) -> list[str]:
        boundaries = [0, *chat_block_ends, len(chat_messages)]
        blocks = (chat_messages[start:end] for start, end in pairwise(boundaries))
        return [self._render_chat_block(block) for block in blocks if block]

    def _render_chat_block(self, chat_messages: list[ChatMessage]) -> str:
        date = chat_messages[0].at.astimezone(self.timezone).date()
        lines = (_escape_tags(message.render(self.timezone)) for message in chat_messages)
        return "\n".join([f'<chat_messages date="{date}">', *lines, "</chat_messages>"])

    def _render_question_block(self, question: Question) -> str:
        asked_at = question.asked_at.astimezone(self.timezone)
        asked = _escape_tags(f"{question.asker}: {question.text}")
        return f"Current time: {asked_at:%Y-%m-%d %H:%M:%S %Z}\n<question>\n{asked}\n</question>"
