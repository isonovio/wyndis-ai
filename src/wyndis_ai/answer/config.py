from dataclasses import dataclass
from typing import Annotated

import msgspec

from wyndis_ai.client.claude import ClaudeConfig

_Characters = Annotated[int, msgspec.Meta(gt=0)]
_Answers = Annotated[int, msgspec.Meta(ge=0)]


@dataclass(frozen=True)
class AnswerConfig:
    instructions_file: str
    max_digest_characters: _Characters = 100_000
    max_answers_per_day: _Answers = 200
    claude: ClaudeConfig = ClaudeConfig("claude-sonnet-5-6")
