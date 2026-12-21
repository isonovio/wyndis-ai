from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Self

import msgspec

_Characters = Annotated[int, msgspec.Meta(gt=0)]
_Answers = Annotated[int, msgspec.Meta(ge=0)]


@dataclass(frozen=True)
class AnswerConfig:
    instructions_file: str
    max_digest_characters: _Characters = 100_000
    max_answers_per_day: _Answers = 200

    def resolved_against(self, folder: Path) -> Self:
        return replace(self, instructions_file=str(folder / self.instructions_file))
