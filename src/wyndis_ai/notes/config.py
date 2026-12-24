from dataclasses import dataclass
from typing import Annotated

import msgspec

_Characters = Annotated[int, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class NotesConfig:
    instructions_file: str
    max_community_characters: _Characters = 10_000
