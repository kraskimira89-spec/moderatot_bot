"""Фильтр нецензурных выражений. Слова из БД + файл bad_words.txt."""
import re
from pathlib import Path
from typing import FrozenSet

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_BAD_WORDS_FILE = _DATA_DIR / "bad_words.txt"

# Кэш слов из БД (обновляется при старте)
_DB_WORDS: frozenset[str] = frozenset()


def _load_file_words() -> tuple[frozenset[str], tuple[str, ...]]:
    """Загрузить слова и regex из файла."""
    words: set[str] = set()
    patterns: list[str] = []
    if _BAD_WORDS_FILE.exists():
        for line in _BAD_WORDS_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("regex:"):
                patterns.append(line[6:].strip())
            else:
                words.add(line.lower())
    return frozenset(words), tuple(patterns)


_FILE_WORDS, _PATTERNS = _load_file_words()


def set_bad_words_from_db(words: frozenset[str] | set[str]) -> None:
    """Установить кэш слов из БД."""
    global _DB_WORDS
    _DB_WORDS = frozenset(w.lower() for w in words)


def get_words() -> frozenset[str]:
    """Все слова для проверки (БД + файл)."""
    return _DB_WORDS | _FILE_WORDS


def contains_profanity(text: str, extra_words: frozenset[str] | None = None) -> bool:
    """
    Проверить, содержит ли текст нецензурные выражения.
    Учитывает вариации написания (латиница/кириллица).
    """
    if not text or not isinstance(text, str):
        return False

    text_lower = text.lower().strip()
    words = get_words() | (extra_words or frozenset())

    for word in words:
        if word in text_lower:
            return True
        pattern = _make_pattern(word)
        if re.search(pattern, text_lower, re.IGNORECASE):
            return True

    for pattern in _PATTERNS:
        if re.search(pattern, text_lower):
            return True

    return False


def _make_pattern(word: str) -> str:
    """Собирает regex с учётом латиницы/кириллицы."""
    char_map = {
        "a": "[aа]", "е": "[eе]", "о": "[oо]", "р": "[pр]", "с": "[cс]",
        "у": "[yу]", "х": "[xх]", "в": "[vв]", "м": "[mм]", "н": "[nн]",
    }
    result = []
    for c in word.lower():
        result.append(char_map.get(c, re.escape(c)))
    return "".join(result)
