"""Фильтр приглашений в другие чаты и «открыток» (шаринг групп/каналов)."""
import re
from typing import Any

# Паттерны приглашений: t.me/joinchat, t.me/+, t.me/c/, t.me/s/
_INVITE_PATTERNS = (
    r"t\.me/joinchat/[a-zA-Z0-9_-]+",
    r"t\.me/\+\w+",
    r"t\.me/c/[-]?\d+",
    r"t\.me/s/\w+",
    r"telegram\.me/joinchat/[a-zA-Z0-9_-]+",
    r"telegram\.me/\+\w+",
    r"telegram\.dog/joinchat/[a-zA-Z0-9_-]+",
)

_INVITE_RE = re.compile("|".join(f"({p})" for p in _INVITE_PATTERNS), re.IGNORECASE)


def contains_invite(text: str | None = None, entities: list[Any] | None = None) -> bool:
    """Проверить наличие invite-ссылок в тексте и/или в entities (url, text_link)."""
    if text and _INVITE_RE.search(text):
        return True
    if entities:
        for e in entities:
            url = getattr(e, "url", None)
            if url and _INVITE_RE.search(url):
                return True
    return False
