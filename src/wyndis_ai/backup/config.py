from dataclasses import dataclass
from typing import Annotated

import msgspec

_Minutes = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class BackupConfig:
    minutes_between_uploads: _Minutes = 5
