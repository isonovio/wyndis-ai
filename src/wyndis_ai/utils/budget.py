def newest_within(texts: list[str], max_characters: int) -> list[str]:
    kept: list[str] = []
    for text in reversed(texts):
        if sum(map(len, kept)) + len(text) > max_characters:
            break
        kept.insert(0, text)
    return kept
