import re

_REMOVED = "[removed]"
_DATE = r"\d{4}-\d{2}-\d{2}|\d{1,2}[-.]\d{1,2}[-.]\d{4}"
_EMAIL = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
_DIGIT_GROUP = r"(?:\(\d+\)|\d+)"
_NUMBER = rf"\+?{_DIGIT_GROUP}(?:[ .-]{_DIGIT_GROUP})+|\d{{7,}}"
_DATE_EMAIL_OR_NUMBER = re.compile(rf"(?<!\w)(?:(?P<date>{_DATE})|(?P<email>{_EMAIL})|(?P<number>{_NUMBER}))(?!\w)")
_DIGITS_IN_PAIRS = re.compile(r"\d\d([ .-])\d\d(?:\1\d\d){3,}")


def remove_emails_and_long_numbers(text: str, allowed_texts: list[str]) -> str:
    return _DATE_EMAIL_OR_NUMBER.sub(lambda found: _kept_or_removed(found, allowed_texts), text)


def _kept_or_removed(found: re.Match[str], allowed_texts: list[str]) -> str:
    detail = found[0]
    is_harmless = found["date"] or (found["number"] and not _is_long_number(detail))
    is_allowed = any(detail in text for text in allowed_texts)
    return detail if is_harmless or is_allowed else _REMOVED


def _is_long_number(number: str) -> bool:
    groups = re.findall(r"\d+", number)
    digit_count, longest_group = sum(map(len, groups)), max(map(len, groups))
    in_groups_like_a_phone_number = digit_count >= 9 and longest_group >= 3
    return longest_group >= 7 or in_groups_like_a_phone_number or bool(_DIGITS_IN_PAIRS.fullmatch(number))
