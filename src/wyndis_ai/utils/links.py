import re

_DOTTED_WORDS = re.compile(r"(?:https?://[\w.-]*\w|(?:[\w-]+\.)+[a-z]{2,}(?!\w))(?:/\S*)?", re.IGNORECASE)
_LINK_ENDINGS = frozenset("app co com dev eu gg info io net nl org ru tv uk xyz".split())
_SCHEME_AND_WWW = re.compile(r"https?://(?:www\.)?|www\.")
_PUNCTUATION_AFTER_A_LINK = ".,!?)\"'"


def remove_links(text: str, allowed_texts: list[str]) -> str:
    """Removes every link that none of the allowed texts contains."""
    return _DOTTED_WORDS.sub(lambda words: _kept_or_removed(words[0], allowed_texts), text)


def _kept_or_removed(dotted_words: str, allowed_texts: list[str]) -> str:
    return "" if _is_link(dotted_words) and not _is_in(dotted_words, allowed_texts) else dotted_words


def _is_link(dotted_words: str) -> bool:
    """Words joined by a dot alone may be a name, as in `Skin.Club`, or two sentences without a space between them."""
    lowercase = dotted_words.lower()
    after_a_dot = lowercase.split(".")[1:]
    return "/" in lowercase or lowercase.startswith("www.") or not _LINK_ENDINGS.isdisjoint(after_a_dot)


def _is_in(link: str, texts: list[str]) -> bool:
    bare_link = _without_scheme_and_www(link).rstrip(_PUNCTUATION_AFTER_A_LINK)
    as_a_whole_link = re.compile(rf"(?<![\w./-]){re.escape(bare_link)}(?![\w/-])")
    return any(as_a_whole_link.search(_without_scheme_and_www(text)) for text in texts)


def _without_scheme_and_www(text: str) -> str:
    return _SCHEME_AND_WWW.sub("", text.lower())
