from dataclasses import dataclass
from datetime import datetime, tzinfo
from itertools import pairwise

from wyndis_ai.chat.messages import ChatMessage, render_chat_block
from wyndis_ai.tags import escape_tags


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
    trusted_texts: list[str]


@dataclass(frozen=True)
class PromptComposer:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo
    max_digest_characters: int

    def compose(
        self,
        web_page_texts: dict[str, str],
        chat_digests: list[str],
        community_notes: str,
        chat_messages: list[ChatMessage],
        chat_block_ends: list[int],
        question: Question,
    ) -> Prompt:
        system_blocks = [self.instructions, *self.knowledge]
        web_page_blocks = self._render_web_page_blocks(web_page_texts)
        digest_blocks = self._render_digest_blocks(chat_digests)
        notes_blocks = self._render_notes_blocks(community_notes)
        chat_blocks = self._render_chat_blocks(chat_messages, chat_block_ends)
        return Prompt(
            system_blocks=system_blocks,
            context_blocks=[*web_page_blocks, *digest_blocks, *notes_blocks, *chat_blocks],
            question_block=self._render_question_block(question),
            trusted_texts=[*system_blocks, *web_page_texts.values()],
        )

    def _render_web_page_blocks(self, web_page_texts: dict[str, str]) -> list[str]:
        pages = web_page_texts.items()
        return [f'<web_page url="{url}">\n{escape_tags(text)}\n</web_page>' for url, text in pages if text]

    def _render_digest_blocks(self, chat_digests: list[str]) -> list[str]:
        stripped = [digest.strip() for digest in chat_digests]
        kept = [escape_tags(digest) for digest in _newest_within(stripped, self.max_digest_characters)]
        return ["\n".join(["<chat_digests>", "\n\n".join(kept), "</chat_digests>"])] if kept else []

    def _render_notes_blocks(self, community_notes: str) -> list[str]:
        return [f"<community_notes>\n{escape_tags(community_notes)}\n</community_notes>"] if community_notes else []

    def _render_chat_blocks(self, chat_messages: list[ChatMessage], chat_block_ends: list[int]) -> list[str]:
        boundaries = [0, *chat_block_ends, len(chat_messages)]
        blocks = (chat_messages[start:end] for start, end in pairwise(boundaries))
        return [render_chat_block(block, self.timezone) for block in blocks if block]

    def _render_question_block(self, question: Question) -> str:
        asked_at = question.asked_at.astimezone(self.timezone)
        asked = escape_tags(f"{question.asker}: {question.text}")
        return f"Current time: {asked_at:%Y-%m-%d %H:%M:%S %Z}\n<question>\n{asked}\n</question>"
