"""Подключение к БД и модели."""
from modbot.db.engine import async_session, init_db
from modbot.db.models import ActionLog, Appeal, BadWord, Ban, Consent, Stats, User
from modbot.db.repositories import (
    deactivate_ban,
    get_bad_words,
    get_chat_ids_with_stats,
    get_chat_stats,
    get_user_warns,
    has_consent,
    log_action,
    log_ban,
    save_appeal,
    save_consent,
    update_stats,
)

__all__ = [
    "async_session", "init_db",
    "ActionLog", "Appeal", "BadWord", "Ban", "Consent", "Stats", "User",
    "deactivate_ban", "get_bad_words", "get_chat_ids_with_stats", "get_chat_stats", "get_user_warns",
    "has_consent", "log_action", "log_ban", "save_appeal", "save_consent", "update_stats",
]
