from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from wyndis_ai.state.partial_files import write_in_one_rename


@dataclass(frozen=True)
class WebMirror:
    root: Path

    def read(self, url: str) -> str:
        file = self._file_of(url)
        return file.read_text("utf-8").strip() if file.exists() else ""

    def save(self, url: str, text: str) -> None:
        file = self._file_of(url)
        file.parent.mkdir(parents=True, exist_ok=True)
        write_in_one_rename(file, f"{text.strip()}\n".encode())

    def _file_of(self, url: str) -> Path:
        return self.root / quote(url, safe="")
