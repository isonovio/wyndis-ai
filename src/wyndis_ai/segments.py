import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import msgspec

from wyndis_ai.records import ChatMessage

_LOG = logging.getLogger(__name__)
_STEM = "%Y%m%dT%H%M%SZ"


def _stem(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(_STEM)


@dataclass(frozen=True)
class Segment:
    chat: Path

    @property
    def digest_file(self) -> Path:
        return self.chat.with_suffix(".md")

    def chat_messages(self, until: datetime) -> list[ChatMessage]:
        complete_lines = self.chat.read_bytes().split(b"\n")[:-1]
        messages = (self._parse_one_message(line) for line in complete_lines)
        return [message for message in messages if message and message.at <= until]

    def save_digest(self, text: str) -> None:
        partial = self.digest_file.with_suffix(".md.partial")
        partial.write_text(text, "utf-8")
        partial.replace(self.digest_file)

    def _parse_one_message(self, line: bytes) -> ChatMessage | None:
        try:
            return ChatMessage.parse(line)
        except msgspec.DecodeError as error:
            _LOG.warning("%s: skipping unreadable line: %s", self.chat.name, error)
            return None


@dataclass(frozen=True)
class Segments:
    root: Path

    def before(self, moment: datetime) -> list[Segment]:
        """Segments started at or before `moment`, oldest first."""
        paths = sorted(self.root.glob("*.jsonl"))
        return [Segment(path) for path in paths if path.stem <= _stem(moment)]

    def start_segment(self, moment: datetime) -> Segment:
        self.root.mkdir(parents=True, exist_ok=True)
        segment = Segment(self.root / f"{_stem(moment)}.jsonl")
        segment.chat.touch(exist_ok=False)
        return segment

    def closed_segments_without_digest(self, moment: datetime) -> list[Segment]:
        closed = self.before(moment)[:-1]
        return [segment for segment in closed if not segment.digest_file.exists()]

    def live_chat_messages(self, moment: datetime) -> list[ChatMessage]:
        undigested = [*self.closed_segments_without_digest(moment), *self.before(moment)[-1:]]
        return [message for segment in undigested for message in segment.chat_messages(moment)]

    def chat_digests(self, moment: datetime) -> list[str]:
        closed = self.before(moment)[:-1]
        texts = (segment.digest_file.read_text("utf-8") for segment in closed if segment.digest_file.exists())
        return [text for text in texts if text.strip()]
