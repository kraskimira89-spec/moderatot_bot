"""Утилиты модерации: лог-канал, уведомления в ЛС."""
import html
import logging
from typing import TYPE_CHECKING

from modbot.config import LOG_CHANNEL_ID, NOTIFY_PM_ON_DELETE

if TYPE_CHECKING:
    from aiogram import Bot

logger = logging.getLogger(__name__)


async def send_to_log_channel(bot: "Bot", text: str, disable_notification: bool = True) -> bool:
    """Отправить сообщение в лог-канал. Возвращает True при успехе."""
    if not LOG_CHANNEL_ID:
        return False
    try:
        await bot.send_message(
            LOG_CHANNEL_ID,
            text,
            disable_notification=disable_notification,
        )
        return True
    except Exception as e:
        logger.warning("Не удалось отправить в лог-канал %s: %s", LOG_CHANNEL_ID, e)
        return False


async def notify_user_deleted(bot: "Bot", user_id: int, reason: str, chat_title: str = "") -> bool:
    """Уведомить пользователя в ЛС о причине удаления. Возвращает True при успехе."""
    if not NOTIFY_PM_ON_DELETE:
        return False
    try:
        msg = "Ваше сообщение удалено"
        if chat_title:
            msg += f" в чате «{html.escape(chat_title)}»"
        msg += f": {html.escape(reason)}.\n\nПравила: /rules"
        await bot.send_message(user_id, msg)
        return True
    except Exception as e:
        logger.debug("Не удалось уведомить user_id=%s в ЛС: %s", user_id, e)
        return False
