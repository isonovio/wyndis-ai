from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import msgspec

from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.state.folder import Folder


class ModelResponse(msgspec.Struct, frozen=True):
    text: str
    model: str
    stop_reason: str | None
    uncached_input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int


class AnswerRecord(msgspec.Struct, frozen=True):
    asked_at: datetime
    channel: str
    asker: TwitchUser
    question: str
    response: ModelResponse | None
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

    def finished_files(self, moment: datetime) -> list[Path]:
        """The UTC days that had ended by `moment`."""
        unfinished = self._file_for(moment.astimezone(UTC).date())
        return sorted(file for file in self.root.glob("*.jsonl") if file < unfinished)

    def _file_for(self, utc_day: date) -> Path:
        return self.folder.file(f"{utc_day}.jsonl")
