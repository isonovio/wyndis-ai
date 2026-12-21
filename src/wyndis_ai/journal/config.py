from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Self

import msgspec

_Minutes = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class JournalConfig:
    digest_instructions_file: str
    minutes_between_checks: _Minutes = 60
    quiet_minutes: _Minutes = 5

    def resolved_against(self, folder: Path) -> Self:
        return replace(self, digest_instructions_file=str(folder / self.digest_instructions_file))
