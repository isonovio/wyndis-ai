import logging

from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.notes.statements import Viewer

_LOG = logging.getLogger(__name__)


def viewers_by_chat_name(chat_messages: list[ChatMessage]) -> dict[str, Viewer]:
    """Each author's name as shown in chat and the viewer behind it, in order of first appearance."""
    viewers: dict[str, Viewer] = {}
    for author in (message.author for message in chat_messages):
        try:
            viewers.setdefault(author.display_name, Viewer(author.id, author.name))
        except ValueError:
            _LOG.warning("no notes for an author whose id or login is not in Twitch's form")
    return viewers
