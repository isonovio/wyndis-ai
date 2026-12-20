from dataclasses import dataclass


@dataclass(frozen=True)
class NotesConfig:
    instructions_file: str
