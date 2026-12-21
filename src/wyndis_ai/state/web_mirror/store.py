from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from wyndis_ai.state.files import read_text, write_in_one_rename
from wyndis_ai.state.folder import Folder


@dataclass(frozen=True)
class WebMirror:
    folder: Folder

    @property
    def root(self) -> Path:
        return self.folder.path

    def read(self, url: str) -> str:
        return read_text(self._file_of(url)).strip()

    def save(self, url: str, text: str) -> None:
        write_in_one_rename(self._file_of(url), f"{text.strip()}\n".encode())

    def _file_of(self, url: str) -> Path:
        return self.folder.file(quote(url, safe=""))
