"""Обработчик модерации сообщений: фильтр, удаление, бан, мут."""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import ChatMemberUpdatedFilter, Command, IS_ADMIN, IS_MEMBER, IS_NOT_MEMBER
from aiogram.types import ChatMemberUpdated, ChatPermissions, Message

from modbot.config import LOG_CHANNEL_ID, NOTIFY_PM_ON_DELETE, RULES_FIRST_DELAY, TEST_MODE, WARN_BAN_COUNT, WARN_MUTE_COUNT, WARN_MUTE_MINUTES
from modbot.db import async_session, deactivate_ban, get_chat_stats, get_user_warns, log_action, log_ban, save_appeal, update_stats
from modbot.filters import check_spam, contains_forbidden_topic, contains_invite, contains_profanity
from modbot.mod_utils import notify_user_deleted, send_to_log_channel
from modbot.texts import BOT_INTRO, RULES, WELCOME

logger = logging.getLogger(__name__)
router = Router(name="moderator")
private_router = Router(name="private")

_START_THROTTLE: dict[int, float] = {}
_THROTTLE_SEC = 15


async def send_normal_start(event: Message, bot: Bot) -> None:
    """Обычное приветствие при /start (когда согласие уже дано)."""
    user_id = event.from_user.id if event.from_user else 0
    now = time.monotonic()
    if user_id in _START_THROTTLE and (now - _START_THROTTLE[user_id]) < _THROTTLE_SEC:
        await event.reply("Правила уже были отправлены. Команда /rules — повторить.")
        return
    _START_THROTTLE[user_id] = now

    from modbot.handlers.consent import _info_keyboard

    name = (event.from_user and event.from_user.first_name) or "Пользователь"
    # 1. Первое сообщение с правилами
    await event.reply(f"👋 Привет, {name}!\n\n{BOT_INTRO}")
    await asyncio.sleep(RULES_FIRST_DELAY)
    # 2. Второе сообщение — полные правила + кнопки
    await event.answer(RULES, reply_markup=_info_keyboard())
    if TEST_MODE:
        await event.answer("🔬 <b>Тестовый режим:</b> отправь любой текст — проверю на запрещённую лексику (без удаления).")


@private_router.message(F.chat.type == ChatType.PRIVATE, Command("rules"))
async def cmd_rules_private(event: Message) -> None:
    """Правила в личке."""
    from modbot.handlers.consent import _info_keyboard

    await event.reply(RULES, reply_markup=_info_keyboard())


@private_router.message(F.chat.type == ChatType.PRIVATE, F.text, ~F.text.startswith("/"))
async def on_private_message(event: Message) -> None:
    """Проверка текста в личке — тест фильтра без удаления."""
    if not TEST_MODE:
        return
    text = event.text or ""
    if not text:
        return
    if contains_profanity(text):
        await event.reply("⚠️ Содержит запрещённую лексику. В группе такое сообщение было бы удалено.")
    else:
        await event.reply("✅ Ок, нарушений не обнаружено.")


async def _delete_and_log(event: Message, bot: Bot, reason: str) -> None:
    """Удалить сообщение, залогировать, уведомить в ЛС и в лог-канал."""
    try:
        await event.delete()
        logger.info("Удалено сообщение %s в чате %s от user_id=%s: %s", event.message_id, event.chat.id, event.from_user.id, reason)
        async with async_session() as session:
            await log_action(
                session,
                action="delete",
                chat_id=event.chat.id,
                user_id=event.from_user.id,
                username=event.from_user.username,
                message_id=event.message_id,
                reason=reason,
            )
            await update_stats(session, event.chat.id, event.from_user.id, "delete")

        if NOTIFY_PM_ON_DELETE and event.from_user:
            await notify_user_deleted(bot, event.from_user.id, reason, getattr(event.chat, "title", ""))

        if LOG_CHANNEL_ID:
            log_text = f"🗑 <b>Удалено</b>\nЧат: {event.chat.title or event.chat.id}\nUser: {event.from_user.mention or event.from_user.id}\nПричина: {reason}"
            await send_to_log_channel(bot, log_text)
    except Exception as e:
        logger.exception("Ошибка при удалении сообщения: %s", e)


def _get_message_text_and_entities(event: Message) -> tuple[str, list]:
    """Текст и entities (включая caption)."""
    text = (event.text or event.caption) or ""
    entities = list(event.entities or []) + list(event.caption_entities or [])
    return text, entities


@router.message(F.chat.type.in_({"group", "supergroup"}), F.text | F.caption)
async def on_message(event: Message, bot: Bot) -> None:
    """Проверка сообщения: нецензурная лексика, спам, приглашения в другие чаты."""
    text, entities = _get_message_text_and_entities(event)
    if not text and not entities:
        return
    if not event.from_user:
        return

    if text and contains_profanity(text):
        await _delete_and_log(event, bot, "нецензурная лексика")
        return

    if text and contains_forbidden_topic(text):
        await _delete_and_log(event, bot, "запрещённая тема (политика/войны/власти)")
        return

    if text:
        spam = check_spam(event.chat.id, event.from_user.id, text)
        if spam.is_spam:
            await _delete_and_log(event, bot, f"спам ({spam.reason})")
            return

    if contains_invite(text, entities) and not await _is_admin(bot, event.chat.id, event.from_user.id):
        await _delete_and_log(event, bot, "приглашение в другой чат/канал")


@router.message(F.chat.type.in_({"group", "supergroup"}), F.forward_origin)
async def on_forwarded(event: Message, bot: Bot) -> None:
    """Пересланные сообщения запрещены (кроме админов)."""
    if not event.from_user:
        return
    if await _is_admin(bot, event.chat.id, event.from_user.id):
        return
    await _delete_and_log(event, bot, "пересланное сообщение")


@router.message(F.chat.type.in_({"group", "supergroup"}), F.chat_shared)
async def on_chat_shared(event: Message, bot: Bot) -> None:
    """Шаринг чата (открытка) — запрещён для не-админов."""
    if not event.from_user:
        return
    if await _is_admin(bot, event.chat.id, event.from_user.id):
        return
    await _delete_and_log(event, bot, "приглашение в другой чат (открытка)")


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_NOT_MEMBER >> IS_MEMBER))
async def on_bot_added(event: ChatMemberUpdated, bot: Bot) -> None:
    """Бот добавлен в чат — представление, через 5 сек правила."""
    try:
        await event.answer(BOT_INTRO)
        await asyncio.sleep(5)
        await event.answer(RULES)
        logger.info("Бот представлен в чате %s", event.chat.id)
    except Exception as e:
        logger.exception("Ошибка при представлении бота: %s", e)


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_ADMIN >> IS_MEMBER))
async def on_bot_demoted(event: ChatMemberUpdated, bot: Bot) -> None:
    """Логирование понижения бота с админа."""
    logger.warning("Бот снят с прав админа в чате %s", event.chat.id)


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("rules"))
async def cmd_rules(event: Message) -> None:
    """Команда /rules — показать правила чата."""
    from modbot.handlers.consent import _info_keyboard

    await event.reply(RULES, reply_markup=_info_keyboard())


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("report"))
async def cmd_report(event: Message, bot: Bot) -> None:
    """Команда /report — жалоба на сообщение (ответом). Отправляется админам и в лог-канал."""
    if not event.reply_to_message or not event.reply_to_message.from_user:
        await event.reply("Ответьте на сообщение, на которое хотите пожаловаться.")
        return

    target = event.reply_to_message.from_user
    reporter = event.from_user
    if not reporter:
        return

    reason = event.text.split(maxsplit=1)[1].strip() if event.text and len(event.text.split(maxsplit=1)) > 1 else "жалоба"

    try:
        report_text = (
            f"🚩 <b>Жалоба</b>\n"
            f"Чат: {event.chat.title or event.chat.id}\n"
            f"На кого: {target.mention or target.id} (@{target.username or '-'})\n"
            f"От кого: {reporter.mention or reporter.id}\n"
            f"Причина: {reason}\n"
            f"ID сообщения: {event.reply_to_message.message_id}"
        )
        if LOG_CHANNEL_ID:
            await send_to_log_channel(bot, report_text)
        admins = await bot.get_chat_administrators(event.chat.id)
        sent = False
        for a in admins:
            if a.user.is_bot:
                continue
            try:
                await bot.send_message(a.user.id, report_text)
                sent = True
                break
            except Exception:
                continue
        if not sent and LOG_CHANNEL_ID:
            sent = True
        await event.reply("Жалоба отправлена администраторам." if sent else "Жалоба зарегистрирована.")
        async with async_session() as session:
            await log_action(
                session,
                action="report",
                chat_id=event.chat.id,
                user_id=target.id,
                username=target.username,
                message_id=event.reply_to_message.message_id,
                reason=f"reporter:{reporter.id} {reason}",
            )
    except Exception as e:
        logger.exception("Ошибка при report: %s", e)
        await event.reply("Не удалось отправить жалобу.")


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("stats"))
async def cmd_stats(event: Message, bot: Bot) -> None:
    """Команда /stats — статистика модерации (только для админов)."""
    if not event.from_user:
        return
    if not await _is_admin(bot, event.chat.id, event.from_user.id):
        await event.reply("Команда только для администраторов.")
        return

    async with async_session() as session:
        rows = await get_chat_stats(session, event.chat.id)

    if not rows:
        await event.reply("Пока нет статистики по этому чату.")
        return

    lines = ["<b>Статистика чата</b>\n"]
    for i, (uid, uname, dels, bans, mutes, warns) in enumerate(rows[:15], 1):
        name = f"@{uname}" if uname else str(uid)
        lines.append(f"{i}. {name}: 🗑{dels} ⚠{warns} 🔇{mutes} 🚫{bans}")
    await event.reply("\n".join(lines))


def _parse_mute_duration(text: str | None) -> tuple[int, str]:
    """Парсит длительность мута и причину. Возвращает (минуты, причина)."""
    default_mins = 60
    default_reason = "мут"
    if not text:
        return default_mins, default_reason
    parts = text.strip().split(maxsplit=2)
    if len(parts) < 2:
        return default_mins, default_reason
    arg = parts[1].strip().lower()
    reason = parts[2].strip() if len(parts) > 2 else ""
    mins = default_mins
    if m := re.match(r"^(\d+)([mhd])?$", arg):
        n = int(m.group(1))
        suffix = m.group(2) or "m"
        if suffix == "m":
            mins = min(max(n, 1), 43200)
        elif suffix == "h":
            mins = min(max(n * 60, 1), 43200)
        elif suffix == "d":
            mins = min(max(n * 1440, 1), 43200)
    reason = reason or f"мут на {mins} мин"
    return mins, reason


async def _is_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    """Проверить, является ли пользователь админом чата."""
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


def _get_target_from_reply(event: Message):
    """Получить целевого пользователя из ответа на сообщение."""
    if event.reply_to_message and event.reply_to_message.from_user:
        return event.reply_to_message.from_user
    return None


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("ban"))
async def cmd_ban(event: Message, bot: Bot) -> None:
    """Команда /ban — полный бан пользователя (ответ на сообщение)."""
    if not event.from_user:
        return
    if not await _is_admin(bot, event.chat.id, event.from_user.id):
        await event.reply("Команда только для администраторов.")
        return

    target = _get_target_from_reply(event)
    if not target:
        await event.reply("Ответьте на сообщение пользователя для бана.")
        return

    reason = event.text.split(maxsplit=1)[1] if event.text and len(event.text.split(maxsplit=1)) > 1 else "команда /ban"

    try:
        await bot.ban_chat_member(event.chat.id, target.id)
        async with async_session() as session:
            await log_ban(
                session,
                chat_id=event.chat.id,
                user_id=target.id,
                banned_by=event.from_user.id,
                ban_type="ban",
                username=target.username,
                reason=reason,
            )
            await log_action(session, action="ban", chat_id=event.chat.id, user_id=target.id, username=target.username, reason=reason)
            await update_stats(session, event.chat.id, target.id, "ban")
        await event.reply(f"Пользователь {target.mention or target.id} заблокирован.")
        if LOG_CHANNEL_ID:
            await send_to_log_channel(bot, f"🚫 Ban: {target.mention or target.id} в {event.chat.title} — {reason}")
        logger.info("Забанен user_id=%s в чате %s", target.id, event.chat.id)
    except Exception as e:
        logger.exception("Ошибка при бане: %s", e)
        await event.reply(f"Не удалось забанить: {e}")


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("mute"))
async def cmd_mute(event: Message, bot: Bot) -> None:
    """Команда /mute [N] — временный мут (N минут, по умолчанию 60). /mute 30, /mute 1h, /mute 1d."""
    if not event.from_user:
        return
    if not await _is_admin(bot, event.chat.id, event.from_user.id):
        await event.reply("Команда только для администраторов.")
        return

    target = _get_target_from_reply(event)
    if not target:
        await event.reply("Ответьте на сообщение пользователя для мута.")
        return

    mins, reason = _parse_mute_duration(event.text)
    until = datetime.now(timezone.utc) + timedelta(minutes=mins)
    perms = ChatPermissions(can_send_messages=False)

    try:
        await bot.restrict_chat_member(event.chat.id, target.id, perms, until_date=until)
        async with async_session() as session:
            await log_ban(
                session,
                chat_id=event.chat.id,
                user_id=target.id,
                banned_by=event.from_user.id,
                ban_type="mute",
                username=target.username,
                reason=reason,
                expires_at=until,
            )
            await log_action(session, action="mute", chat_id=event.chat.id, user_id=target.id, username=target.username, reason=reason)
            await update_stats(session, event.chat.id, target.id, "mute")
        until_str = f"до {until.strftime('%H:%M %d.%m')}" if mins < 1440 else f"на {mins // 60}ч"
        await event.reply(f"Пользователь {target.mention or target.id} замьючен {until_str}.")
        if LOG_CHANNEL_ID:
            await send_to_log_channel(bot, f"🔇 Mute: {target.mention or target.id} в {event.chat.title} на {mins} мин — {reason}")
        logger.info("Мут user_id=%s в чате %s на %s мин", target.id, event.chat.id, mins)
    except Exception as e:
        logger.exception("Ошибка при муте: %s", e)
        await event.reply(f"Не удалось замьютить: {e}")


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("unmute"))
async def cmd_unmute(event: Message, bot: Bot) -> None:
    """Команда /unmute — снять мут (восстановить права)."""
    if not event.from_user:
        return
    if not await _is_admin(bot, event.chat.id, event.from_user.id):
        await event.reply("Команда только для администраторов.")
        return

    target = _get_target_from_reply(event)
    if not target:
        await event.reply("Ответьте на сообщение пользователя для снятия мута.")
        return

    full_perms = ChatPermissions(
        can_send_messages=True,
        can_send_audios=True,
        can_send_documents=True,
        can_send_photos=True,
        can_send_videos=True,
        can_send_video_notes=True,
        can_send_voice_notes=True,
        can_send_polls=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True,
        can_invite_users=True,
    )
    try:
        await bot.restrict_chat_member(event.chat.id, target.id, full_perms)
        async with async_session() as session:
            await deactivate_ban(session, event.chat.id, target.id, "mute")
        await event.reply(f"Мут с пользователя {target.mention or target.id} снят.")
        logger.info("Unmute user_id=%s в чате %s", target.id, event.chat.id)
    except Exception as e:
        logger.exception("Ошибка при unmute: %s", e)
        await event.reply(f"Не удалось снять мут: {e}")


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("unban"))
async def cmd_unban(event: Message, bot: Bot) -> None:
    """Команда /unban — разбанить (ответ на сообщение или /unban user_id)."""
    if not event.from_user:
        return
    if not await _is_admin(bot, event.chat.id, event.from_user.id):
        await event.reply("Команда только для администраторов.")
        return

    target = _get_target_from_reply(event)
    user_id = target.id if target else None
    if not user_id and event.text:
        parts = event.text.split(maxsplit=1)
        if len(parts) > 1 and parts[1].isdigit():
            user_id = int(parts[1])
    if not user_id:
        await event.reply("Ответьте на сообщение пользователя или укажите: /unban user_id")
        return

    try:
        await bot.unban_chat_member(event.chat.id, user_id)
        async with async_session() as session:
            await deactivate_ban(session, event.chat.id, user_id, "ban")
        name = target.mention if target else str(user_id)
        await event.reply(f"Пользователь {name} разбанен.")
        logger.info("Unban user_id=%s в чате %s", user_id, event.chat.id)
    except Exception as e:
        logger.exception("Ошибка при unban: %s", e)
        await event.reply(f"Не удалось разбанить: {e}")


@router.message(F.chat.type.in_({"group", "supergroup"}), Command("warn"))
async def cmd_warn(event: Message, bot: Bot) -> None:
    """Команда /warn — предупреждение. При N варнах — авто-мут, при M — авто-бан."""
    if not event.from_user:
        return
    if not await _is_admin(bot, event.chat.id, event.from_user.id):
        await event.reply("Команда только для администраторов.")
        return

    if not event.reply_to_message or not event.reply_to_message.from_user:
        await event.reply("Ответьте на сообщение пользователя для предупреждения.")
        return

    target = event.reply_to_message.from_user
    reason = event.text.split(maxsplit=1)[1] if event.text and len(event.text.split(maxsplit=1)) > 1 else "команда /warn"

    try:
        async with async_session() as session:
            await log_action(
                session,
                action="warn",
                chat_id=event.chat.id,
                user_id=target.id,
                username=target.username,
                message_id=event.reply_to_message.message_id,
                reason=reason,
            )
            await update_stats(session, event.chat.id, target.id, "warn")
            warns = await get_user_warns(session, event.chat.id, target.id)

        if warns >= WARN_BAN_COUNT:
            await bot.ban_chat_member(event.chat.id, target.id)
            async with async_session() as session:
                await log_ban(session, chat_id=event.chat.id, user_id=target.id, banned_by=event.from_user.id, ban_type="ban", username=target.username, reason=f"авто-бан ({warns} варнов)")
                await log_action(session, action="ban", chat_id=event.chat.id, user_id=target.id, username=target.username, reason=f"авто: {warns} варнов")
                await update_stats(session, event.chat.id, target.id, "ban")
            await event.reply(f"Пользователь {target.mention or target.id} заблокирован (авто-бан: {warns} предупреждений).")
        elif warns >= WARN_MUTE_COUNT:
            until = datetime.now(timezone.utc) + timedelta(minutes=WARN_MUTE_MINUTES)
            perms = ChatPermissions(can_send_messages=False)
            await bot.restrict_chat_member(event.chat.id, target.id, perms, until_date=until)
            async with async_session() as session:
                await log_ban(session, chat_id=event.chat.id, user_id=target.id, banned_by=event.from_user.id, ban_type="mute", username=target.username, reason=f"авто-мут ({warns} варнов)", expires_at=until)
                await log_action(session, action="mute", chat_id=event.chat.id, user_id=target.id, username=target.username, reason=f"авто: {warns} варнов")
                await update_stats(session, event.chat.id, target.id, "mute")
            await event.reply(f"Пользователь {target.mention or target.id} замьючен на {WARN_MUTE_MINUTES} мин (авто: {warns} предупреждений).")
        else:
            await event.reply(f"Пользователю {target.mention or target.id} выдано предупреждение ({warns}/{WARN_BAN_COUNT}).")

        if LOG_CHANNEL_ID:
            await send_to_log_channel(bot, f"⚠ Warn: {target.mention or target.id} в чате {event.chat.title} — всего {warns} варнов")
        logger.info("Warn user_id=%s в чате %s, всего %s", target.id, event.chat.id, warns)
    except Exception as e:
        logger.exception("Ошибка при warn: %s", e)
        await event.reply(f"Ошибка: {e}")
