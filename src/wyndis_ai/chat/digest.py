from dataclasses import dataclass
from datetime import tzinfo

from wyndis_ai.chat.messages import ChatMessage, render_chat_block
from wyndis_ai.redaction import remove_emails_and_long_numbers

_REQUEST = "Write the digest of the chat above."
_NOTHING_TO_KEEP = "NOTHING"


@dataclass(frozen=True)
class DigestComposer:
    instructions: str
    knowledge: list[str]
    timezone: tzinfo

    @property
    def system_blocks(self) -> list[str]:
        return [self.instructions, *self.knowledge]

    def compose_request(self, chat_messages: list[ChatMessage]) -> str:
        return f"{render_chat_block(chat_messages, self.timezone)}\n{_REQUEST}"

    def compose_digest(self, chat_messages: list[ChatMessage], model_reply: str) -> str:
        without_private_numbers = remove_emails_and_long_numbers(model_reply, self.system_blocks)
        summary = "\n".join(line.strip() for line in without_private_numbers.splitlines() if line.strip())
        if summary.strip(".").upper() in ("", _NOTHING_TO_KEEP):
            return ""
        return f"{self._render_period(chat_messages)}\n{summary}\n"

    def _render_period(self, chat_messages: list[ChatMessage]) -> str:
        start = chat_messages[0].at.astimezone(self.timezone)
        end = chat_messages[-1].at.astimezone(self.timezone)
        end_format = "%H:%M" if end.date() == start.date() else "%Y-%m-%d %H:%M"
        return f"{start:%Y-%m-%d %H:%M} to {end:{end_format}}"
