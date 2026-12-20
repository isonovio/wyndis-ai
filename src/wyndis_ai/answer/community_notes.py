from wyndis_ai.notes.statements import Subject, Topic, Viewer
from wyndis_ai.notes.store import Notes


def _heading(subject: Subject) -> str:
    match subject:
        case Topic(name=name):
            return f"topic {name}"
        case Viewer(name=login):
            return f"viewer {login}"


def render_community_notes(notes: Notes) -> str:
    """Every subject's notes, in an order that stays the same from one question to the next."""
    subjects: list[Subject] = [*notes.topics(), *notes.viewers()]
    sections = ((_heading(subject), notes.read(subject)) for subject in subjects)
    return "\n\n".join(f"{heading}\n{text}" for heading, text in sections if text)
