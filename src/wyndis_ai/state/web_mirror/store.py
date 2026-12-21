from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from wyndis_ai.state.folder import Folder


@dataclass(frozen=True)
class WebMirror:
    folder: Folder

    @property
    def root(self) -> Path:
        return self.folder.path

    def read(self, url: str) -> str:
        return self.folder.read(self._file_of(url)).strip()

    def save(self, url: str, text: str) -> None:
        self.folder.write(self._file_of(url), f"{text.strip()}\n".encode())

    def _file_of(self, url: str) -> Path:
        return self.root / quote(url, safe="")
