from dataclasses import dataclass

from wyndis_ai.core.community import Channel, Community, is_web_address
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

    def system_blocks_of_channel(self, instructions_file: str, community: Community, channel: Channel) -> list[str]:
        """
        {instructions}
        ---
        {knowledge text}
        ---
        …
        ---
        This is the channel twitch.tv/{login}. Its local time is {timezone}.
        """
        this_channel = f"This is the channel {channel.address}. Its local time is {community.timezone}."
        return [*self.texts([instructions_file, *community.knowledge_files]), this_channel]

    def system_blocks_of_community(self, instructions_file: str, community: Community) -> list[str]:
        """
        {instructions}
        ---
        {knowledge text}
        ---
        …
        ---
        Channels: twitch.tv/{login}, …. Local time: {timezone}.
        """
        addresses = ", ".join(channel.address for channel in community.channels)
        its_channels = f"Channels: {addresses}. Local time: {community.timezone}."
        return [*self.texts([instructions_file, *community.knowledge_files]), its_channels]

    def _read(self, source: str) -> str:
        if is_web_address(source):
            return self.web_mirror.read(source)
        return self.state.file_of(source).read_text("utf-8").strip()
