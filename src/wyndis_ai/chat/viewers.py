import contextlib

from wyndis_ai.notes.statements import Viewer
from wyndis_ai.records.chat import ChatMessage


def viewers_by_chat_name(chat_messages: list[ChatMessage]) -> dict[str, Viewer]:
    """Each author's name as shown in chat and the viewer behind it, in order of first appearance, without authors
    whose id or login is not in Twitch's form."""
    viewers: dict[str, Viewer] = {}
    for author in (message.author for message in chat_messages):
        with contextlib.suppress(ValueError):
            viewers.setdefault(author.display_name, Viewer(author.id, author.name))
    return viewers
