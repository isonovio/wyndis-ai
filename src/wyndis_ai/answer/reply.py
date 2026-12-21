import re

from wyndis_ai.utils.redaction import remove_emails_and_long_numbers

_NIGHTBOT_MESSAGE_LIMIT = 400
_COMMAND_PREFIXES = "/.!"
_LINK = re.compile(r"(?:https?://)?(?:[\w-]+\.)+[a-z]{2,}(?!\w)(?:/\S*)?", re.IGNORECASE)
_SCHEME_AND_WWW = re.compile(r"https?://(?:www\.)?|www\.")
_PUNCTUATION_AFTER_A_LINK = ".,!?)\"'"


def sanitise_for_chat(model_text: str, trusted_texts: list[str]) -> str:
    printable = "".join(character for character in model_text if character.isprintable() or character.isspace())
    without_private_numbers = remove_emails_and_long_numbers(printable, trusted_texts)
    with_allowed_links_only = _LINK.sub(lambda link: _keep_if_found(link[0], trusted_texts), without_private_numbers)
    one_line = " ".join(with_allowed_links_only.split())
    without_command_prefix = one_line.lstrip(_COMMAND_PREFIXES + " ")
    without_nightbot_variables = without_command_prefix.replace("$(", "(")
    return _shorten(without_nightbot_variables)


def _without_scheme_and_www(text: str) -> str:
    return _SCHEME_AND_WWW.sub("", text.lower())


def _keep_if_found(link: str, texts: list[str]) -> str:
    bare_link = _without_scheme_and_www(link).rstrip(_PUNCTUATION_AFTER_A_LINK)
    as_a_whole_link = re.compile(rf"(?<![\w./-]){re.escape(bare_link)}(?![\w/-])")
    return link if any(as_a_whole_link.search(_without_scheme_and_www(text)) for text in texts) else ""


def _shorten(text: str) -> str:
    if len(text) <= _NIGHTBOT_MESSAGE_LIMIT:
        return text
    return text[: _NIGHTBOT_MESSAGE_LIMIT - 1].rstrip() + "…"
