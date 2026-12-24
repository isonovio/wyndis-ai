from dataclasses import dataclass

from wyndis_ai.core.channel import is_web_address
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.folder import State


@dataclass(frozen=True)
class Sources:
    """Reads the files a prompt is given: a path from the state, a web address from its copy in the mirror."""

    state: State
    web_mirror: WebMirror

    def read(self, sources: list[str]) -> dict[str, str]:
        """The text of each source by its name; a page not mirrored yet, or any empty text, is left out."""
        texts = {source: self._read(source) for source in sources}
        return {source: text for source, text in texts.items() if text}

    def texts(self, sources: list[str]) -> list[str]:
        return list(self.read(sources).values())

    def _read(self, source: str) -> str:
        if is_web_address(source):
            return self.web_mirror.read(source)
        return self.state.file_of(source).read_text("utf-8").strip()
