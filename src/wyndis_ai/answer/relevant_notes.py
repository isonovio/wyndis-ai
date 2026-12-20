import re
from collections.abc import Iterable

from wyndis_ai.answer.prompt import Question
from wyndis_ai.chat.messages import ChatMessage
from wyndis_ai.chat.viewers import viewers_by_chat_name
from wyndis_ai.notes.statements import Subject, Topic, Viewer
from wyndis_ai.notes.store import Notes

_WORD = re.compile(r"\w+")


def _identity(subject: Subject) -> tuple[str, str]:
    match subject:
        case Topic(name=name):
            return "topic", name
        case Viewer(id=viewer_id):
            return "viewer", viewer_id


def _heading(subject: Subject, chat_names_by_id: dict[str, str]) -> str:
    match subject:
        case Topic(name=name):
            return f"topic {name}"
        case Viewer(id=viewer_id, name=login):
            return f"viewer {chat_names_by_id.get(viewer_id, login)}"


def _each_once(subjects: Iterable[Subject]) -> list[Subject]:
    first_by_identity: dict[tuple[str, str], Subject] = {}
    for subject in subjects:
        first_by_identity.setdefault(_identity(subject), subject)
    return list(first_by_identity.values())


def _viewers_by_folded_name(notes: Notes, in_chat: dict[str, Viewer]) -> dict[str, Viewer]:
    with_notes = {viewer.name: viewer for viewer in notes.viewers()}
    by_login = {viewer.name: viewer for viewer in in_chat.values()}
    by_chat_name = {chat_name.casefold(): viewer for chat_name, viewer in in_chat.items()}
    return with_notes | by_login | by_chat_name


def _asking_or_named(question: Question, viewers_by_folded_name: dict[str, Viewer]) -> list[Viewer]:
    words = [question.asker.casefold(), *_WORD.findall(question.text.casefold())]
    return [viewers_by_folded_name[word] for word in words if word in viewers_by_folded_name]


def _whole_sections_within(max_characters: int, sections: Iterable[str]) -> list[str]:
    kept: list[str] = []
    for section in sections:
        if sum(map(len, kept)) + len(section) <= max_characters:
            kept.append(section)
    return kept


def render_relevant_notes(
    notes: Notes, question: Question, live_chat_messages: list[ChatMessage], max_characters: int
) -> str:
    """Whole subjects within the budget: who asks or is named, then topics, live chatters and the latest updated."""
    in_chat_latest_first = viewers_by_chat_name(live_chat_messages[::-1])
    asking_or_named = _asking_or_named(question, _viewers_by_folded_name(notes, in_chat_latest_first))
    others = [*notes.topics(), *in_chat_latest_first.values(), *notes.subjects_latest_first()]
    chat_names_by_id = {viewer.id: chat_name for chat_name, viewer in in_chat_latest_first.items()}
    sections = (
        f"{_heading(subject, chat_names_by_id)}\n{notes.read(subject)}"
        for subject in _each_once([*asking_or_named, *others])
        if notes.read(subject)
    )
    return "\n\n".join(_whole_sections_within(max_characters, sections))
