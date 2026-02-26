# FILE: shared/db_persistence.py

import json
import logging
from typing import Dict, Optional

from telegram.ext import BasePersistence, PersistenceInput
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

from database.db_config import get_database_url

LOGGER = logging.getLogger(__name__)

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS bot_persistence (
    store_type VARCHAR(30) NOT NULL,
    store_key VARCHAR(255) NOT NULL,
    data JSON,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (store_type, store_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
"""


class MySQLPersistence(BasePersistence):
    """Professional persistence backend using MySQL instead of PicklePersistence."""

    def __init__(self):
        super().__init__(
            store_data=PersistenceInput(
                bot_data=True,
                chat_data=False,
                user_data=True,
                callback_data=False
            )
        )
        self._engine = None
        self._sessionmaker = None

    async def _ensure_db(self):
        """Lazily create engine and table on first use."""
        if self._engine is None:
            self._engine = create_async_engine(
                get_database_url(),
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=5
            )
            self._sessionmaker = async_sessionmaker(
                bind=self._engine,
                class_=AsyncSession,
                expire_on_commit=False
            )
            async with self._engine.begin() as conn:
                await conn.execute(text(CREATE_TABLE_SQL))
            LOGGER.info("MySQLPersistence: Database table ensured.")

    async def _load(self, store_type: str, store_key: str) -> Optional[dict]:
        await self._ensure_db()
        async with self._sessionmaker() as session:
            result = await session.execute(
                text("SELECT data FROM bot_persistence WHERE store_type=:t AND store_key=:k"),
                {"t": store_type, "k": store_key}
            )
            row = result.fetchone()
            if row and row[0]:
                return row[0] if isinstance(row[0], dict) else json.loads(row[0])
            return None

    async def _save(self, store_type: str, store_key: str, data) -> None:
        await self._ensure_db()
        try:
            json_data = json.dumps(data, default=str, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            LOGGER.warning(f"MySQLPersistence: Failed to serialize {store_type}/{store_key}: {e}")
            return
        async with self._sessionmaker() as session:
            await session.execute(
                text("""
                    INSERT INTO bot_persistence (store_type, store_key, data)
                    VALUES (:t, :k, :d)
                    ON DUPLICATE KEY UPDATE data=:d, updated_at=CURRENT_TIMESTAMP
                """),
                {"t": store_type, "k": store_key, "d": json_data}
            )
            await session.commit()

    async def _delete(self, store_type: str, store_key: str) -> None:
        await self._ensure_db()
        async with self._sessionmaker() as session:
            await session.execute(
                text("DELETE FROM bot_persistence WHERE store_type=:t AND store_key=:k"),
                {"t": store_type, "k": store_key}
            )
            await session.commit()

    async def _load_all(self, store_type: str) -> dict:
        await self._ensure_db()
        async with self._sessionmaker() as session:
            result = await session.execute(
                text("SELECT store_key, data FROM bot_persistence WHERE store_type=:t"),
                {"t": store_type}
            )
            out = {}
            for key, data in result.fetchall():
                if data:
                    out[key] = data if isinstance(data, dict) else json.loads(data)
            return out

    # ─── Bot Data ─────────────────────────────────
    async def get_bot_data(self) -> dict:
        return await self._load("bot_data", "global") or {}

    async def update_bot_data(self, data: dict) -> None:
        await self._save("bot_data", "global", data)

    async def refresh_bot_data(self, bot_data: dict) -> None:
        pass

    # ─── User Data ────────────────────────────────
    async def get_user_data(self) -> Dict[int, dict]:
        raw = await self._load_all("user_data")
        return {int(k): v for k, v in raw.items()}

    async def update_user_data(self, user_id: int, data: dict) -> None:
        if data:
            await self._save("user_data", str(user_id), data)
        else:
            await self._delete("user_data", str(user_id))

    async def refresh_user_data(self, user_id: int, user_data: dict) -> None:
        pass

    async def drop_user_data(self, user_id: int) -> None:
        await self._delete("user_data", str(user_id))

    # ─── Chat Data (disabled) ─────────────────────
    async def get_chat_data(self) -> Dict[int, dict]:
        return {}

    async def update_chat_data(self, chat_id: int, data: dict) -> None:
        pass

    async def refresh_chat_data(self, chat_id: int, chat_data: dict) -> None:
        pass

    async def drop_chat_data(self, chat_id: int) -> None:
        pass

    # ─── Conversations ────────────────────────────
    async def get_conversations(self, name: str) -> dict:
        data = await self._load("conversation", name)
        if not data:
            return {}
        result = {}
        for k, v in data.items():
            try:
                parts = k.split(",")
                key = tuple(int(x) for x in parts)
                result[key] = v
            except (ValueError, TypeError):
                continue
        return result

    async def update_conversation(self, name: str, key, new_state) -> None:
        conv_data = await self._load("conversation", name) or {}
        str_key = ",".join(str(x) for x in key) if isinstance(key, tuple) else str(key)
        if new_state is None:
            conv_data.pop(str_key, None)
        else:
            conv_data[str_key] = new_state
        await self._save("conversation", name, conv_data)

    # ─── Callback Data (disabled) ─────────────────
    async def get_callback_data(self):
        return None

    async def update_callback_data(self, data) -> None:
        pass

    # ─── Flush & Close ────────────────────────────
    async def flush(self) -> None:
        LOGGER.info("MySQLPersistence: Flushed.")

    async def close(self) -> None:
        if self._engine:
            await self._engine.dispose()
            LOGGER.info("MySQLPersistence: Engine disposed.")