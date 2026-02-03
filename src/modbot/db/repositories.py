"""Репозитории для записи логов и статистики."""
from datetime import datetime
from typing import Optional

from sqlalchemy import distinct, select
from sqlalchemy.ext.asyncio import AsyncSession

from modbot.db.models import ActionLog, Appeal, BadWord, Ban, Consent, Stats, User


async def get_or_create_user(
    session: AsyncSession,
    user_id: int,
    username: Optional[str] = None,
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
) -> User:
    """Получить или создать пользователя."""
    result = await session.execute(select(User).where(User.user_id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        user = User(user_id=user_id, username=username, first_name=first_name, last_name=last_name)
        session.add(user)
        await session.commit()
        await session.refresh(user)
    return user


async def has_consent(session: AsyncSession, user_id: int, chat_id: int) -> bool:
    """Проверить, дал ли пользователь согласие в данном чате."""
    result = await session.execute(
        select(Consent).where(Consent.user_id == user_id, Consent.chat_id == chat_id).order_by(Consent.agreed_at.desc()).limit(1)
    )
    row = result.scalar_one_or_none()
    return row is not None and row.rules_agreed and row.personal_data_agreed


async def save_consent(
    session: AsyncSession,
    user_id: int,
    chat_id: int,
    username: Optional[str],
    first_name: Optional[str],
    last_name: Optional[str],
    rules_agreed: bool,
    personal_data_agreed: bool,
    mailing_agreed: bool,
) -> None:
    """Сохранить согласие пользователя."""
    await get_or_create_user(session, user_id, username, first_name, last_name)
    consent = Consent(
        user_id=user_id,
        chat_id=chat_id,
        rules_agreed=rules_agreed,
        personal_data_agreed=personal_data_agreed,
        mailing_agreed=mailing_agreed,
    )
    session.add(consent)
    await session.commit()


async def get_user_warns(session: AsyncSession, chat_id: int, user_id: int) -> int:
    """Количество предупреждений пользователя в чате."""
    result = await session.execute(select(Stats).where(Stats.chat_id == chat_id, Stats.user_id == user_id))
    row = result.scalar_one_or_none()
    return row.warns if row else 0


async def get_chat_ids_with_stats(session: AsyncSession) -> list[int]:
    """Список chat_id из stats (чаты, где бот активен)."""
    result = await session.execute(select(distinct(Stats.chat_id)))
    return [r[0] for r in result.scalars().all()]


async def get_chat_stats(session: AsyncSession, chat_id: int) -> list[tuple[int, str, int, int, int, int]]:
    """Статистика чата: user_id, username, deletions, bans, mutes, warns."""
    result = await session.execute(select(Stats).where(Stats.chat_id == chat_id).order_by(Stats.updated_at.desc()))
    rows = result.scalars().all()
    return [(r.user_id, r.username or "", r.deletions, r.bans, r.mutes, r.warns) for r in rows]


async def save_appeal(
    session: AsyncSession,
    user_id: int,
    chat_id: int,
    text: Optional[str] = None,
) -> Appeal:
    """Сохранить апелляцию."""
    appeal = Appeal(user_id=user_id, chat_id=chat_id, text=text)
    session.add(appeal)
    await session.commit()
    return appeal


async def get_bad_words(session: AsyncSession) -> set[str]:
    """Загрузить все запрещённые слова из БД."""
    result = await session.execute(select(BadWord.word))
    return {r[0].lower() for r in result.scalars().all()}


async def log_ban(
    session: AsyncSession,
    chat_id: int,
    user_id: int,
    banned_by: int,
    ban_type: str,
    username: Optional[str] = None,
    reason: Optional[str] = None,
    expires_at: Optional[datetime] = None,
) -> Ban:
    """Записать бан/мут в таблицу bans."""
    ban = Ban(
        chat_id=chat_id,
        user_id=user_id,
        username=username,
        ban_type=ban_type,
        banned_by=banned_by,
        reason=reason,
        expires_at=expires_at,
        is_active=True,
    )
    session.add(ban)
    await session.commit()
    return ban


async def deactivate_ban(
    session: AsyncSession,
    chat_id: int,
    user_id: int,
    ban_type: str,
) -> bool:
    """Деактивировать последний активный бан/мут."""
    result = await session.execute(
        select(Ban)
        .where(
            Ban.chat_id == chat_id,
            Ban.user_id == user_id,
            Ban.ban_type == ban_type,
            Ban.is_active == True,
        )
        .order_by(Ban.created_at.desc())
        .limit(1)
    )
    row = result.scalar_one_or_none()
    if row:
        row.is_active = False
        await session.commit()
        return True
    return False


async def log_action(
    session: AsyncSession,
    action: str,
    chat_id: int,
    user_id: int,
    username: Optional[str] = None,
    message_id: Optional[int] = None,
    reason: Optional[str] = None,
) -> None:
    """Записать действие в лог."""
    log = ActionLog(
        action=action,
        chat_id=chat_id,
        user_id=user_id,
        username=username,
        message_id=message_id,
        reason=reason,
    )
    session.add(log)
    await session.commit()


async def update_stats(
    session: AsyncSession,
    chat_id: int,
    user_id: int,
    action: str,
) -> None:
    """Обновить счётчик статистики по пользователю."""
    result = await session.execute(select(Stats).where(Stats.chat_id == chat_id, Stats.user_id == user_id))
    row = result.scalar_one_or_none()

    if row:
        if action == "delete":
            row.deletions += 1
        elif action == "ban":
            row.bans += 1
        elif action == "mute":
            row.mutes += 1
        elif action == "warn":
            row.warns += 1
        row.updated_at = datetime.utcnow()
    else:
        row = Stats(chat_id=chat_id, user_id=user_id)
        if action == "delete":
            row.deletions = 1
        elif action == "ban":
            row.bans = 1
        elif action == "mute":
            row.mutes = 1
        elif action == "warn":
            row.warns = 1
        session.add(row)

    await session.commit()
