import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import msgspec

from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.partial_files import write_in_one_rename

_LOG = logging.getLogger(__name__)
_STEM = "%Y%m%dT%H%M%SZ"
_BLANK_LINES = re.compile(r"\n\s*\n")


def _stem(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime(_STEM)


def _text_or_empty(file: Path) -> str:
    return file.read_text("utf-8").strip() if file.exists() else ""


@dataclass(frozen=True)
class Segment:
    chat: Path

    def chat_messages(self, until: datetime) -> list[ChatMessage]:
        complete_lines = self.chat.read_bytes().split(b"\n")[:-1]
        messages = (self._parse_one_message(line) for line in complete_lines)
        return [message for message in messages if message and message.at <= until]

    def _parse_one_message(self, line: bytes) -> ChatMessage | None:
        try:
            return ChatMessage.parse(line)
        except msgspec.DecodeError as error:
            _LOG.warning("%s: skipping unreadable line: %s", self.chat.name, error)
            return None


@dataclass(frozen=True)
class Segments:
    root: Path

    @property
    def digest_file(self) -> Path:
        return self.root / "digest.md"

    def before(self, moment: datetime) -> list[Segment]:
        """Segments started at or before `moment`, oldest first."""
        paths = sorted(self._segments_folder.glob("*.jsonl"))
        return [Segment(path) for path in paths if path.stem <= _stem(moment)]

    def start_segment(self, moment: datetime) -> Segment:
        self._segments_folder.mkdir(parents=True, exist_ok=True)
        segment = Segment(self._segments_folder / f"{_stem(moment)}.jsonl")
        segment.chat.touch(exist_ok=False)
        return segment

    def closed_segments_awaiting_digest(self, moment: datetime) -> list[Segment]:
        digested_until = _text_or_empty(self._digested_until_file)
        return [segment for segment in self.before(moment)[:-1] if segment.chat.stem > digested_until]

    def live_segments(self, moment: datetime) -> list[Segment]:
        return [*self.closed_segments_awaiting_digest(moment), *self.before(moment)[-1:]]

    def digest_entries(self) -> list[str]:
        digest = _text_or_empty(self.digest_file)
        return _BLANK_LINES.split(digest) if digest else []

    def record_digest_of(self, segment: Segment, entry: str) -> None:
        """Appends the entry, if there is one, and marks the segment and every older one as digested."""
        if entry.strip():
            entries = "\n\n".join([*self.digest_entries(), entry.strip()])
            write_in_one_rename(self.digest_file, f"{entries}\n".encode())
        write_in_one_rename(self._digested_until_file, segment.chat.stem.encode())

    @property
    def _segments_folder(self) -> Path:
        return self.root / "segments"

    @property
    def _digested_until_file(self) -> Path:
        return self.root / "digested-until.txt"
