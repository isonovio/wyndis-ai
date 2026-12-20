from dataclasses import dataclass
from typing import Annotated

import msgspec

_Minutes = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class JournalConfig:
    digest_instructions_file: str
    minutes_between_checks: _Minutes = 60
    quiet_minutes: _Minutes = 5
