from dataclasses import dataclass
from typing import Annotated

import msgspec

_Minutes = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class AlertsConfig:
    minutes_between_repeats: _Minutes = 60
