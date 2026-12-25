from collections.abc import Mapping

from wyndis_ai.notes.statements import Viewer, WholeCommunity
from wyndis_ai.notes.store import Notes


def render_notes(notes: Notes, viewers: Mapping[str, Viewer]) -> str:
    """The notes about the community under a `community` heading, then those about the given viewers, each under a
    `viewer <name>` heading with the name given for them, in an order that stays the same from one call to the next; a
    subject without notes is left out."""
    about_viewers = [(f"viewer {name}", notes.read(viewer)) for name, viewer in viewers.items()]
    sections = [("community", notes.read(WholeCommunity())), *about_viewers]
    return "\n\n".join(f"{heading}\n{text}" for heading, text in sections if text)
