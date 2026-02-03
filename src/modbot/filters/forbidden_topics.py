"""Фильтр запрещённых тем: политика, войны, власти."""
import re
from pathlib import Path

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_FILE = _DATA_DIR / "forbidden_topics.txt"

_words: set[str] = set()
_patterns: list[re.Pattern] = []


def _load() -> tuple[set[str], list[re.Pattern]]:
    words: set[str] = set()
    patterns: list[re.Pattern] = []
    if _FILE.exists():
        for line in _FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.lower().startswith("regex:"):
                try:
                    patterns.append(re.compile(line[6:].strip(), re.IGNORECASE))
                except re.error:
                    continue
            else:
                words.add(line.lower())
    return words, patterns


def _ensure_loaded() -> None:
    global _words, _patterns
    if not _words and not _patterns:
        _words, _patterns = _load()


def contains_forbidden_topic(text: str) -> bool:
    """Проверить, содержит ли текст обсуждение политики, войн или властей."""
    if not text or not isinstance(text, str):
        return False
    _ensure_loaded()
    text_lower = text.lower()
    for w in _words:
        if w in text_lower:
            return True
    for p in _patterns:
        if p.search(text):
            return True
    return False
