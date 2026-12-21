from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import msgspec

from wyndis_ai.client.claude import ClaudeResponse
from wyndis_ai.state.folder import Folder


class AnswerRecord(msgspec.Struct, frozen=True):
    asked_at: datetime
    channel: str
    asker: str
    question: str
    response: ClaudeResponse | None
    chat_message: str
    error: str | None


@dataclass(frozen=True)
class AnswerLog:
    folder: Folder

    @property
    def root(self) -> Path:
        return self.folder.root

    def append(self, record: AnswerRecord) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self._file_for(record.asked_at.astimezone(UTC).date()).open("ab") as file:
            file.write(msgspec.json.encode(record) + b"\n")

    def count_on(self, utc_day: date) -> int:
        file = self._file_for(utc_day)
        return len(file.read_bytes().splitlines()) if file.exists() else 0

    def _file_for(self, utc_day: date) -> Path:
        return self.folder.file(f"{utc_day}.jsonl")
