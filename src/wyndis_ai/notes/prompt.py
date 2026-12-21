from collections.abc import Mapping

from wyndis_ai.notes.statements import Viewer
from wyndis_ai.notes.store import Notes


def render_notes(notes: Notes, viewers: Mapping[str, Viewer]) -> str:
    """Every topic's notes, then the notes of the given viewers under the names given for them, each under a
    `topic <name>` or `viewer <name>` heading, in an order that stays the same from one call to the next; a
    subject without notes is left out."""
    about_topics = [(f"topic {topic.name}", notes.read(topic)) for topic in notes.topics()]
    about_viewers = [(f"viewer {name}", notes.read(viewer)) for name, viewer in viewers.items()]
    return "\n\n".join(f"{heading}\n{text}" for heading, text in [*about_topics, *about_viewers] if text)
