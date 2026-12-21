from dataclasses import dataclass
from pathlib import Path

from wyndis_ai.state.web_mirror.store import WebMirror


def is_web_address(source: str) -> bool:
    return source.startswith("https://")


@dataclass(frozen=True)
class Sources:
    """Reads the files a prompt is given: a path from disk, a web address from its copy in the mirror."""

    web_mirror: WebMirror

    def read(self, sources: list[str]) -> dict[str, str]:
        """The text of each source by its name; a page not mirrored yet, or any empty text, is left out."""
        texts = {source: self._read(source) for source in sources}
        return {source: text for source, text in texts.items() if text}

    def texts(self, sources: list[str]) -> list[str]:
        return list(self.read(sources).values())

    def _read(self, source: str) -> str:
        return self.web_mirror.read(source) if is_web_address(source) else Path(source).read_text("utf-8").strip()
