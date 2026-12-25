from wyndis_ai.utils.links import remove_links
from wyndis_ai.utils.redaction import remove_emails_and_long_numbers

_NIGHTBOT_MESSAGE_LIMIT = 400
_COMMAND_PREFIXES = "/.!"


def sanitise_for_chat(model_text: str, trusted_texts: list[str]) -> str:
    printable = "".join(character for character in model_text if character.isprintable() or character.isspace())
    without_private_numbers = remove_emails_and_long_numbers(printable, trusted_texts)
    without_unknown_links = remove_links(without_private_numbers, trusted_texts)
    one_line = " ".join(without_unknown_links.split())
    without_command_prefix = one_line.lstrip(_COMMAND_PREFIXES + " ")
    without_nightbot_variables = without_command_prefix.replace("$(", "(")
    return _shorten(without_nightbot_variables)


def _shorten(text: str) -> str:
    if len(text) <= _NIGHTBOT_MESSAGE_LIMIT:
        return text
    return text[: _NIGHTBOT_MESSAGE_LIMIT - 1].rstrip() + "…"
