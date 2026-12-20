from datetime import datetime
from typing import Annotated, Self

import msgspec


class SpeechEntry(msgspec.Struct, frozen=True):
    at: Annotated[datetime, msgspec.Meta(tz=True)]
    text: str

    @classmethod
    def parse(cls, line: bytes) -> Self:
        return msgspec.json.decode(line, type=cls)

    def to_line(self) -> bytes:
        return msgspec.json.encode(self) + b"\n"
