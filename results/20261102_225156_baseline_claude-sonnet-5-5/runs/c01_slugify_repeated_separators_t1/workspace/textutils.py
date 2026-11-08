"""Small text helpers."""
import re
import unicodedata


def slugify(text: str) -> str:
    """Lowercase, ASCII-fold, and join words with single hyphens."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", "-", text.lower())
    return text.strip("-")


def word_count(text: str) -> int:
    """Count words. Apostrophes stay inside a word; other punctuation does not."""
    return len(re.findall(r"[A-Za-z0-9']+", text))


def truncate(text: str, limit: int, suffix: str = "...") -> str:
    """Shorten text to at most `limit` characters, ending with `suffix` if it was cut."""
    if len(text) <= limit:
        return text
    return text[: limit - len(suffix)] + suffix
