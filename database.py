"""Simple SQLite database for tracking research history and avoiding duplicates."""

import os
import aiosqlite
import logging
from config import DB_PATH

logger = logging.getLogger(__name__)


async def init_db():
    """Create database and tables if they don't exist."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS research_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                report TEXT NOT NULL,
                model_used TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS seen_urls (
                url TEXT PRIMARY KEY,
                first_seen DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS agent_state (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        await db.commit()
    logger.info("Database initialized at %s", DB_PATH)


async def save_report(report: str, model: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO research_reports (report, model_used) VALUES (?, ?)",
            (report, model),
        )
        await db.commit()


async def get_report_count() -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT COUNT(*) FROM research_reports")
        row = await cursor.fetchone()
        return row[0] if row else 0


async def is_url_seen(url: str) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("SELECT 1 FROM seen_urls WHERE url = ?", (url,))
        return await cursor.fetchone() is not None


async def mark_url_seen(url: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO seen_urls (url) VALUES (?)", (url,)
        )
        await db.commit()


async def set_state(key: str, value: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO agent_state (key, value) VALUES (?, ?)",
            (key, value),
        )
        await db.commit()


async def get_state(key: str) -> str | None:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT value FROM agent_state WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        return row[0] if row else None
