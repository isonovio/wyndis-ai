from dataclasses import dataclass
from typing import Annotated

import msgspec

_Minutes = Annotated[float, msgspec.Meta(gt=0)]


@dataclass(frozen=True)
class WebMirrorConfig:
    minutes_between_refreshes: _Minutes = 60
