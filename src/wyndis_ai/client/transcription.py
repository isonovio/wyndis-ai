from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class TranscriptionError(Exception):
    pass


@dataclass(frozen=True)
class Utterance:
    start_seconds: float
    text: str


class Transcriber(Protocol):
    async def transcribe(self, audio_file: Path) -> list[Utterance]:
        """What is said in the file, in order, timed from its start; a failed request is a `TranscriptionError`."""
        ...
