"""Точка входа: запуск бота."""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

from modbot.config import BOT_TOKEN, DATABASE_URL, RULES_REMINDER_HOURS
from modbot.db import async_session, get_bad_words, get_chat_ids_with_stats, init_db
from modbot.filters.profanity import set_bad_words_from_db
from modbot.handlers import consent_router, moderator_router, private_router
from modbot.texts import RULES
from modbot.logging_conf import setup_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    setup_logging()

    if not BOT_TOKEN:
        logger.error("BOT_TOKEN не задан в .env")
        return

    if not DATABASE_URL:
        logger.error("DATABASE_URL или параметры БД не заданы в .env")
        return

    await init_db()
    logger.info("БД инициализирована")

    async with async_session() as session:
        words = await get_bad_words(session)
        set_bad_words_from_db(words)
    logger.info("Загружено %d запрещённых слов из БД", len(words))

    bot = Bot(
        token=BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(consent_router)
    dp.include_router(private_router)
    dp.include_router(moderator_router)

    async def rules_reminder_task() -> None:
        """Периодическое напоминание правил в чатах."""
        if RULES_REMINDER_HOURS <= 0:
            return
        while True:
            await asyncio.sleep(RULES_REMINDER_HOURS * 3600)
            try:
                async with async_session() as session:
                    chat_ids = await get_chat_ids_with_stats(session)
                for cid in chat_ids:
                    try:
                        await bot.send_message(cid, f"📋 <b>Напоминание правил</b>\n\n{RULES}")
                    except Exception:
                        pass
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("Ошибка reminder: %s", e)

    updates = dp.resolve_used_update_types() or ["message", "chat_member", "my_chat_member", "callback_query"]
    try:
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("Бот запущен (polling)")
        reminder = asyncio.create_task(rules_reminder_task()) if RULES_REMINDER_HOURS > 0 else None
        await dp.start_polling(bot, allowed_updates=updates)
    finally:
        if reminder:
            reminder.cancel()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
