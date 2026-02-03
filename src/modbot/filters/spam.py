"""Фильтры спама: флуд, повторы, капс, ссылки."""
import re
import time
from collections import deque
from dataclasses import dataclass
from typing import Optional


def _spam_config():
    from modbot.config import (
        SPAM_CAPS_MIN_LEN,
        SPAM_CAPS_RATIO,
        SPAM_DUPLICATE_MAX,
        SPAM_FLOOD_COUNT,
        SPAM_FLOOD_WINDOW,
        SPAM_MAX_LINKS,
        SPAM_REPEAT_CHARS,
    )
    return {
        "flood_count": max(2, SPAM_FLOOD_COUNT),
        "flood_window": max(5, SPAM_FLOOD_WINDOW),
        "duplicate_max": max(2, SPAM_DUPLICATE_MAX),
        "repeat_chars": max(3, SPAM_REPEAT_CHARS),
        "max_links": max(1, SPAM_MAX_LINKS),
        "caps_ratio": max(0.5, min(1.0, SPAM_CAPS_RATIO)),
        "caps_min_len": max(5, SPAM_CAPS_MIN_LEN),
    }

# Словарь: (chat_id, user_id) -> deque[(timestamp, text)]
_flood_cache: dict[tuple[int, int], deque[tuple[float, str]]] = {}


def _cleanup_old(cache: deque[tuple[float, str]], window_sec: float) -> None:
    now = time.monotonic()
    while cache and (now - cache[0][0]) > window_sec:
        cache.popleft()


def _get_cache(chat_id: int, user_id: int) -> deque[tuple[float, str]]:
    key = (chat_id, user_id)
    if key not in _flood_cache:
        _flood_cache[key] = deque(maxlen=50)
    return _flood_cache[key]


def is_flood(chat_id: int, user_id: int, text: str) -> bool:
    """Флуд: слишком много сообщений за короткое время."""
    cfg = _spam_config()
    cache = _get_cache(chat_id, user_id)
    now = time.monotonic()
    _cleanup_old(cache, cfg["flood_window"])
    cache.append((now, text))
    return len(cache) >= cfg["flood_count"]


def is_duplicate(chat_id: int, user_id: int, text: str) -> bool:
    """Повтор: то же сообщение несколько раз подряд (включая текущее)."""
    cfg = _spam_config()
    cache = _get_cache(chat_id, user_id)
    text_norm = text.strip().lower()[:200]
    if not text_norm:
        return False
    count = 1
    for _, t in reversed(cache):
        if t.strip().lower()[:200] == text_norm:
            count += 1
            if count >= cfg["duplicate_max"]:
                return True
        else:
            break
    return False


def is_long_repeat(text: str) -> bool:
    """Повтор одного символа: аааааа, ......"""
    cfg = _spam_config()
    n = cfg["repeat_chars"]
    if len(text.strip()) < n:
        return False
    return bool(re.search(rf"(.)\1{{{n - 1},}}", text))


def is_link_spam(text: str) -> bool:
    """Слишком много ссылок в одном сообщении."""
    cfg = _spam_config()
    url_pattern = r"https?://\S+|t\.me/\w+|www\.\S+"
    links = re.findall(url_pattern, text, re.IGNORECASE)
    return len(links) > cfg["max_links"]


def is_mention_spam(text: str, max_mentions: int = 5) -> bool:
    """Слишком много @упоминаний в одном сообщении."""
    mentions = len(re.findall(r"@\w+", text))
    return mentions > max_mentions


def is_caps_spam(text: str) -> bool:
    """Чрезмерный капс."""
    cfg = _spam_config()
    letters = [c for c in text if c.isalpha()]
    if len(letters) < cfg["caps_min_len"]:
        return False
    caps = sum(1 for c in letters if c.isupper())
    return caps / len(letters) >= cfg["caps_ratio"]


@dataclass
class SpamResult:
    is_spam: bool
    reason: Optional[str] = None


def check_spam(chat_id: int, user_id: int, text: str, max_mentions: int | None = None) -> SpamResult:
    """Проверка на спам. Возвращает SpamResult с причиной при обнаружении."""
    if not text or not text.strip():
        return SpamResult(False)

    if is_duplicate(chat_id, user_id, text):
        return SpamResult(True, "повтор сообщения")

    if is_flood(chat_id, user_id, text):
        return SpamResult(True, "флуд")

    if is_long_repeat(text):
        return SpamResult(True, "повтор символов")

    if is_link_spam(text):
        return SpamResult(True, "слишком много ссылок")

    if max_mentions is None:
        try:
            from modbot.config import MAX_MENTIONS
            max_mentions = MAX_MENTIONS
        except ImportError:
            max_mentions = 5
    if is_mention_spam(text, max_mentions):
        return SpamResult(True, "слишком много упоминаний")

    if is_caps_spam(text):
        return SpamResult(True, "чрезмерный капс")

    return SpamResult(False)
