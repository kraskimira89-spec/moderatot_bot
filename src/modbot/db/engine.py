"""Подключение к PostgreSQL через SQLAlchemy async."""
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from modbot.config import DATABASE_URL
from modbot.db.models import Base

engine = create_async_engine(
    DATABASE_URL,
    echo=False,
)

async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def init_db() -> None:
    """Создание таблиц при старте."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
