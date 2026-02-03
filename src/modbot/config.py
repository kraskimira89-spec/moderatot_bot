"""Загрузка конфигурации из переменных окружения."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default).strip()


def _int_env(key: str, default: int = 0) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except ValueError:
        return default


def _float_env(key: str, default: float = 0.0) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except ValueError:
        return default


BOT_TOKEN = _env("BOT_TOKEN")
DB_HOST = _env("DB_HOST")
DB_PORT = _int_env("DB_PORT", 5432)
DB_USER = _env("DB_USER")
DB_PASSWORD = _env("DB_PASSWORD")
DB_NAME = _env("DB_NAME")

# DATABASE_URL может быть задана напрямую или собирается из компонентов
DATABASE_URL = _env("DATABASE_URL")
if not DATABASE_URL and all((DB_HOST, DB_USER, DB_PASSWORD, DB_NAME)):
    DATABASE_URL = f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

LOG_LEVEL = _env("LOG_LEVEL", "INFO").upper()
LOG_FILE = _env("LOG_FILE", "logs/modbot.log")
LOG_FORMAT = _env("LOG_FORMAT", "text").lower()  # text | json
TEST_MODE = _env("TEST_MODE", "false").lower() in ("1", "true", "yes", "on")

# Спам-фильтры
SPAM_FLOOD_COUNT = _int_env("SPAM_FLOOD_COUNT", 5)
SPAM_FLOOD_WINDOW = _int_env("SPAM_FLOOD_WINDOW", 10)
SPAM_DUPLICATE_MAX = _int_env("SPAM_DUPLICATE_MAX", 2)
SPAM_REPEAT_CHARS = _int_env("SPAM_REPEAT_CHARS", 5)
SPAM_MAX_LINKS = _int_env("SPAM_MAX_LINKS", 3)
SPAM_CAPS_RATIO = _float_env("SPAM_CAPS_RATIO", 0.7)
SPAM_CAPS_MIN_LEN = _int_env("SPAM_CAPS_MIN_LEN", 15)

# Модерация
LOG_CHANNEL_ID = _int_env("LOG_CHANNEL_ID", 0)
WARN_MUTE_COUNT = _int_env("WARN_MUTE_COUNT", 3)
WARN_MUTE_MINUTES = _int_env("WARN_MUTE_MINUTES", 1440)
WARN_BAN_COUNT = _int_env("WARN_BAN_COUNT", 5)
MAX_MENTIONS = _int_env("MAX_MENTIONS", 5)
NOTIFY_PM_ON_DELETE = _env("NOTIFY_PM_ON_DELETE", "true").lower() in ("1", "true", "yes")
RULES_REMINDER_HOURS = _int_env("RULES_REMINDER_HOURS", 0)
RULES_FIRST_DELAY = _int_env("RULES_FIRST_DELAY", 15)
RULES_CONSENT_DELAY = _int_env("RULES_CONSENT_DELAY", 10)

# Создаём каталог для логов
if LOG_FILE:
    Path(LOG_FILE).parent.mkdir(parents=True, exist_ok=True)
