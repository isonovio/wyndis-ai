from dataclasses import dataclass
from datetime import tzinfo

from wyndis_ai.prompt import Prompt, render_chat_block
from wyndis_ai.records import ChatMessage

_REQUEST = "Write the digest of the chat above."
_NOTHING_TO_KEEP = "NOTHING"


@dataclass(frozen=True)
class DigestComposer:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo

    def compose_prompt(self, chat_messages: list[ChatMessage]) -> Prompt:
        chat_block = render_chat_block(chat_messages, self.timezone)
        return Prompt(
            system_blocks=[self.instructions, *self.knowledge],
            context_blocks=[],
            question_block=f"{chat_block}\n{_REQUEST}",
        )

    def compose_digest(self, chat_messages: list[ChatMessage], model_reply: str) -> str:
        summary = model_reply.strip()
        if summary.strip(".").upper() in ("", _NOTHING_TO_KEEP):
            return ""
        return f"{self._render_period(chat_messages)}\n{summary}\n"

    def _render_period(self, chat_messages: list[ChatMessage]) -> str:
        start = chat_messages[0].at.astimezone(self.timezone)
        end = chat_messages[-1].at.astimezone(self.timezone)
        end_format = "%H:%M" if end.date() == start.date() else "%Y-%m-%d %H:%M"
        return f"{start:%Y-%m-%d %H:%M} to {end:{end_format}}"
