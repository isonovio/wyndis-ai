from dataclasses import dataclass
from typing import Annotated

import msgspec

_Days = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class RetentionConfig:
    days: _Days = 30
