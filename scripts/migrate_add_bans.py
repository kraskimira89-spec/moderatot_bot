"""Миграция: добавить таблицу bans и колонку mutes в stats."""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlalchemy import text

from modbot.db.engine import engine, init_db


async def migrate() -> None:
    await init_db()
    async with engine.begin() as conn:
        try:
            await conn.execute(text("ALTER TABLE stats ADD COLUMN mutes integer DEFAULT 0"))
            print("Колонка mutes добавлена в stats")
        except Exception as e:
            if "already exists" in str(e).lower() or "duplicate column" in str(e).lower():
                print("Колонка mutes уже есть")
            else:
                raise
    print("Миграция завершена")


if __name__ == "__main__":
    asyncio.run(migrate())
