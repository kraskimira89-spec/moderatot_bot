"""Скрипт загрузки словаря запрещённых слов в БД. Источник: LDNOOBW (GitHub)."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modbot.db.engine import async_session, init_db
from modbot.db.models import BadWord

_DATA_DIR = Path(__file__).resolve().parent.parent / "src" / "modbot" / "data"
DATA_FILE = _DATA_DIR / "bad_words_seed.json"


async def seed() -> None:
    await init_db()
    if not DATA_FILE.exists():
        print(f"Файл {DATA_FILE} не найден. Создайте его с ключами lang -> [words]")
        return

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    total = 0
    async with async_session() as session:
        result = await session.execute(select(BadWord.word))
        existing = {r[0].lower() for r in result.scalars().all()}

        for lang, words in data.items():
            for w in words:
                word = str(w).strip().lower()
                if not word or word in existing:
                    continue
                session.add(BadWord(word=word, lang=lang))
                existing.add(word)
                total += 1
        await session.commit()
    print(f"Добавлено слов: {total}")


if __name__ == "__main__":
    asyncio.run(seed())
