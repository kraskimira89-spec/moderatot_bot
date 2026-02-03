"""Обработчик формы согласий для новых пользователей."""
import logging

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import ChatMemberUpdatedFilter, Command, IS_NOT_MEMBER, IS_MEMBER
from aiogram.types import CallbackQuery, ChatMemberUpdated, InlineKeyboardButton, InlineKeyboardMarkup, Message

from modbot.config import LOG_CHANNEL_ID, RULES_CONSENT_DELAY, RULES_FIRST_DELAY
from modbot.db import async_session, has_consent, save_appeal, save_consent
from modbot.mod_utils import send_to_log_channel
from modbot.texts import (
    BOT_INTRO,
    CONSENT_CONFIRM,
    CONSENT_DONE,
    CONSENT_ERR,
    CONSENT_GREETING,
    CONSENT_MAIL,
    CONSENT_PD,
    CONSENT_RULES,
    POLICY_PD,
    RULES,
    WELCOME,
)

logger = logging.getLogger(__name__)
consent_router = Router(name="consent")


def _info_keyboard(back_to: str | None = None) -> InlineKeyboardMarkup:
    """Клавиатура: Правила и Политика. back_to: 'form' | 'intro' | None."""
    rows = [
        [InlineKeyboardButton(text="📋 Правила чата", callback_data="btn_rules")],
        [InlineKeyboardButton(text="🔒 Политика обработки данных", callback_data="btn_policy")],
    ]
    if back_to == "form":
        rows.append([InlineKeyboardButton(text="◀ К форме согласий", callback_data="btn_back:form")])
    elif back_to == "intro":
        rows.append([InlineKeyboardButton(text="◀ Назад", callback_data="btn_back:intro")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _consent_keyboard(r: int, p: int, m: int) -> InlineKeyboardMarkup:
    """Клавиатура с галочками. r=rules, p=personal_data, m=mailing. 0/1."""
    state = f"{r}{p}{m}"

    def btn(label: str, action: str) -> InlineKeyboardButton:
        return InlineKeyboardButton(text=label, callback_data=f"c_{action}:{state}")

    check = "☑"
    uncheck = "☐"
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn(f"{check if r else uncheck} {CONSENT_RULES}", "r")],
        [btn(f"{check if p else uncheck} {CONSENT_PD}", "p")],
        [btn(f"{check if m else uncheck} {CONSENT_MAIL}", "m")],
        [InlineKeyboardButton(text=CONSENT_CONFIRM, callback_data=f"c_ok:{state}")],
    ])


def _parse_state(state: str) -> tuple[int, int, int]:
    r = int(state[0]) if len(state) > 0 else 0
    p = int(state[1]) if len(state) > 1 else 0
    m = int(state[2]) if len(state) > 2 else 0
    return r, p, m


def _consent_form_text(name: str) -> str:
    return f"👋 <b>Привет, {name}!</b>\n\n{CONSENT_GREETING}"


def _get_info_keyboard_for_rules_policy(prev_text: str) -> InlineKeyboardMarkup:
    """Определить back_to по предыдущему тексту."""
    if CONSENT_GREETING in prev_text:
        return _info_keyboard(back_to="form")
    if BOT_INTRO in prev_text:
        return _info_keyboard(back_to="intro")
    return _info_keyboard()


@consent_router.callback_query(F.data == "btn_rules")
async def cb_rules(cb: CallbackQuery) -> None:
    """Кнопка «Правила чата»."""
    if cb.message:
        prev = cb.message.text or ""
        await cb.message.edit_text(RULES, reply_markup=_get_info_keyboard_for_rules_policy(prev))
    await cb.answer()


@consent_router.callback_query(F.data == "btn_policy")
async def cb_policy(cb: CallbackQuery) -> None:
    """Кнопка «Политика обработки данных»."""
    if cb.message:
        prev = cb.message.text or ""
        await cb.message.edit_text(POLICY_PD.strip(), reply_markup=_get_info_keyboard_for_rules_policy(prev))
    await cb.answer()


@consent_router.callback_query(F.data.startswith("btn_back:"))
async def cb_back(cb: CallbackQuery) -> None:
    """Кнопка «Назад» — вернуться к форме или к приветствию."""
    if not cb.message or not cb.from_user or not cb.data:
        await cb.answer()
        return
    _, target = cb.data.split(":", 1) if ":" in cb.data else (None, "form")
    name = cb.from_user.first_name or "Пользователь"
    if target == "form":
        text = _consent_form_text(name)
        keyboard = _consent_keyboard(0, 0, 0)
        full_kb = InlineKeyboardMarkup(inline_keyboard=[*keyboard.inline_keyboard, *_info_keyboard().inline_keyboard])
    else:
        text = f"👋 Привет, {name}!\n\n{BOT_INTRO}"
        full_kb = _info_keyboard()
    await cb.message.edit_text(text, reply_markup=full_kb)
    await cb.answer()


@consent_router.callback_query(F.data.startswith("c_"))
async def on_consent_callback(cb: CallbackQuery, bot: Bot) -> None:
    """Обработка нажатий на галочки и подтверждение."""
    if not cb.data or not cb.message or not cb.from_user:
        return

    parts = cb.data.split(":", 1)
    if len(parts) != 2:
        return
    action, state = parts[0], parts[1]
    r, p, m = _parse_state(state)

    if action == "c_r":
        r = 1 - r
    elif action == "c_p":
        p = 1 - p
    elif action == "c_m":
        m = 1 - m
    elif action == "c_ok":
        if r and p:
            try:
                async with async_session() as session:
                    await save_consent(
                        session,
                        user_id=cb.from_user.id,
                        chat_id=cb.message.chat.id,
                        username=cb.from_user.username,
                        first_name=cb.from_user.first_name,
                        last_name=cb.from_user.last_name,
                        rules_agreed=True,
                        personal_data_agreed=True,
                        mailing_agreed=bool(m),
                    )
                await cb.message.edit_text(CONSENT_DONE)
                await cb.answer()
                logger.info("Согласие получено user_id=%s chat_id=%s", cb.from_user.id, cb.message.chat.id)
            except Exception as e:
                logger.exception("Ошибка сохранения согласия: %s", e)
                await cb.answer("Ошибка сохранения", show_alert=True)
        else:
            await cb.answer(CONSENT_ERR, show_alert=True)
        return
    else:
        return

    keyboard = _consent_keyboard(r, p, m)
    await cb.message.edit_reply_markup(reply_markup=keyboard)
    await cb.answer()


async def _show_consent_if_needed(bot: Bot, chat_id: int, user_id: int, name: str) -> bool:
    """Показать правила (2 сообщения с задержками), затем форму согласий. Возвращает True если показали."""
    import asyncio

    async with async_session() as session:
        if await has_consent(session, user_id, chat_id):
            return False

    # 1. Первое сообщение с правилами (краткие)
    await bot.send_message(chat_id, f"👋 Привет, {name}!\n\n{BOT_INTRO}")
    await asyncio.sleep(RULES_FIRST_DELAY)

    # 2. Второе сообщение — полные правила
    await bot.send_message(chat_id, RULES)
    await asyncio.sleep(RULES_CONSENT_DELAY)

    # 3. Форма согласий с кнопками
    text = f"{CONSENT_GREETING}"
    keyboard = _consent_keyboard(0, 0, 0)
    full_kb = InlineKeyboardMarkup(inline_keyboard=[*keyboard.inline_keyboard, *_info_keyboard().inline_keyboard])
    await bot.send_message(chat_id, text, reply_markup=full_kb)
    return True


@consent_router.message(F.chat.type == ChatType.PRIVATE, Command("start"))
async def cmd_start_consent(event: Message, bot: Bot) -> None:
    """/start в личке — форма согласий или приветствие."""
    if not event.from_user:
        return
    name = event.from_user.first_name or "Пользователь"
    if await _show_consent_if_needed(bot, event.chat.id, event.from_user.id, name):
        return
    from modbot.handlers.moderator import send_normal_start
    await send_normal_start(event, bot)


@consent_router.message(F.chat.type == ChatType.PRIVATE, Command("appeal"))
async def cmd_appeal(event: Message, bot: Bot) -> None:
    """Апелляция для забаненных — отправить заявку админам."""
    if not event.from_user:
        return
    text = event.text.split(maxsplit=1)[1].strip() if event.text and len(event.text.split(maxsplit=1)) > 1 else ""
    try:
        async with async_session() as session:
            appeal = await save_appeal(session, event.from_user.id, 0, text or None)
        appeal_msg = (
            f"📩 <b>Апелляция</b>\n"
            f"User: {event.from_user.mention or event.from_user.id} (@{event.from_user.username or '-'})\n"
            f"ID: {event.from_user.id}\n"
        )
        if text:
            appeal_msg += f"Текст: {text[:500]}"
        if LOG_CHANNEL_ID:
            await send_to_log_channel(bot, appeal_msg)
        await event.reply("Апелляция отправлена. Администраторы рассмотрят её в ближайшее время.")
        logger.info("Appeal от user_id=%s", event.from_user.id)
    except Exception as e:
        logger.exception("Ошибка appeal: %s", e)
        await event.reply("Не удалось отправить апелляцию.")


@consent_router.message(F.chat.type == ChatType.PRIVATE, Command("help"))
async def cmd_help(event: Message) -> None:
    """Справка по командам."""
    text = """
<b>Команды:</b>

/start — начало работы, форма согласий
/help — эта справка
/rules — правила чата
/appeal [текст] — апелляция при бане

Для админов в группах: /warn, /mute, /ban, /unmute, /unban, /report, /stats
"""
    await event.reply(text, reply_markup=_info_keyboard())


@consent_router.chat_member(ChatMemberUpdatedFilter(member_status_changed=IS_NOT_MEMBER >> IS_MEMBER))
async def on_new_member_consent(event: ChatMemberUpdated, bot: Bot) -> None:
    """Новый участник в группе — форма согласий или приветствие."""
    if not event.new_chat_member.user:
        return
    if event.new_chat_member.user.is_bot:
        return
    user = event.new_chat_member.user
    name = user.first_name or "Участник"
    if await _show_consent_if_needed(bot, event.chat.id, user.id, name):
        logger.info("Форма согласий отправлена user_id=%s chat_id=%s", user.id, event.chat.id)
    else:
        await event.answer(f"👋 {name}!{WELCOME}", reply_markup=_info_keyboard())
