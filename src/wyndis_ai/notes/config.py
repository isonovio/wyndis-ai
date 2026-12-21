from dataclasses import dataclass, replace
from pathlib import Path
from typing import Self


@dataclass(frozen=True)
class NotesConfig:
    instructions_file: str

    def resolved_against(self, folder: Path) -> Self:
        return replace(self, instructions_file=str(folder / self.instructions_file))
