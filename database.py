"""SQLite database for tracking research history, bookmarks, preferences, and trends."""

import os
import aiosqlite
import logging
from datetime import datetime, timezone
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
        # Bookmarks table
        await db.execute("""
            CREATE TABLE IF NOT EXISTS bookmarks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL,
                title TEXT,
                url TEXT,
                snippet TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # User preferences table
        await db.execute("""
            CREATE TABLE IF NOT EXISTS user_preferences (
                chat_id TEXT PRIMARY KEY,
                notifications_enabled INTEGER DEFAULT 1,
                quiet_start TEXT,
                quiet_end TEXT,
                subscribed_categories TEXT DEFAULT ''
            )
        """)
        # Trend tracking — records each mention of a tool/topic
        await db.execute("""
            CREATE TABLE IF NOT EXISTS trend_mentions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                url TEXT,
                source TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Health log for error tracking
        await db.execute("""
            CREATE TABLE IF NOT EXISTS health_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                level TEXT NOT NULL,
                message TEXT NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        await db.commit()
    logger.info("Database initialized at %s", DB_PATH)


# ── Reports ───────────────────────────────────────────────────────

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


async def get_reports_since(since: str) -> list[dict]:
    """Get reports since a timestamp (ISO format)."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT timestamp, report, model_used FROM research_reports WHERE timestamp >= ? ORDER BY timestamp",
            (since,),
        )
        rows = await cursor.fetchall()
        return [{"timestamp": r[0], "report": r[1], "model": r[2]} for r in rows]


async def export_reports(limit: int = 50) -> list[dict]:
    """Export recent reports."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT timestamp, report, model_used FROM research_reports ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [{"timestamp": r[0], "report": r[1], "model": r[2]} for r in rows]


# ── URL Deduplication ─────────────────────────────────────────────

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


async def mark_urls_seen(urls: list[str]):
    """Batch mark multiple URLs as seen."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executemany(
            "INSERT OR IGNORE INTO seen_urls (url) VALUES (?)",
            [(u,) for u in urls],
        )
        await db.commit()


async def filter_unseen_urls(urls: list[str]) -> list[str]:
    """Return only URLs that haven't been seen before."""
    if not urls:
        return []
    async with aiosqlite.connect(DB_PATH) as db:
        placeholders = ",".join("?" for _ in urls)
        cursor = await db.execute(
            f"SELECT url FROM seen_urls WHERE url IN ({placeholders})", urls
        )
        seen = {row[0] for row in await cursor.fetchall()}
        return [u for u in urls if u not in seen]


# ── Agent State ───────────────────────────────────────────────────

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


# ── Bookmarks ─────────────────────────────────────────────────────

async def save_bookmark(chat_id: str, title: str, url: str, snippet: str = ""):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO bookmarks (chat_id, title, url, snippet) VALUES (?, ?, ?, ?)",
            (chat_id, title, url, snippet),
        )
        await db.commit()


async def get_bookmarks(chat_id: str, limit: int = 20) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT id, title, url, snippet, timestamp FROM bookmarks WHERE chat_id = ? ORDER BY timestamp DESC LIMIT ?",
            (chat_id, limit),
        )
        rows = await cursor.fetchall()
        return [{"id": r[0], "title": r[1], "url": r[2], "snippet": r[3], "timestamp": r[4]} for r in rows]


async def delete_bookmark(chat_id: str, bookmark_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "DELETE FROM bookmarks WHERE id = ? AND chat_id = ?",
            (bookmark_id, chat_id),
        )
        await db.commit()
        return cursor.rowcount > 0


# ── User Preferences ─────────────────────────────────────────────

async def get_user_prefs(chat_id: str) -> dict:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT notifications_enabled, quiet_start, quiet_end, subscribed_categories FROM user_preferences WHERE chat_id = ?",
            (chat_id,),
        )
        row = await cursor.fetchone()
        if row:
            return {
                "notifications_enabled": bool(row[0]),
                "quiet_start": row[1],
                "quiet_end": row[2],
                "subscribed_categories": row[3] or "",
            }
        return {"notifications_enabled": True, "quiet_start": None, "quiet_end": None, "subscribed_categories": ""}


async def set_user_pref(chat_id: str, **kwargs):
    """Update specific user preferences. Valid keys: notifications_enabled, quiet_start, quiet_end, subscribed_categories."""
    async with aiosqlite.connect(DB_PATH) as db:
        # Ensure row exists
        await db.execute(
            "INSERT OR IGNORE INTO user_preferences (chat_id) VALUES (?)", (chat_id,)
        )
        for key, value in kwargs.items():
            if key in ("notifications_enabled", "quiet_start", "quiet_end", "subscribed_categories"):
                await db.execute(
                    f"UPDATE user_preferences SET {key} = ? WHERE chat_id = ?",
                    (value, chat_id),
                )
        await db.commit()


async def get_all_user_prefs() -> dict[str, dict]:
    """Get preferences for all users."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT chat_id, notifications_enabled, quiet_start, quiet_end, subscribed_categories FROM user_preferences"
        )
        rows = await cursor.fetchall()
        result = {}
        for r in rows:
            result[r[0]] = {
                "notifications_enabled": bool(r[1]),
                "quiet_start": r[2],
                "quiet_end": r[3],
                "subscribed_categories": r[4] or "",
            }
        return result


# ── Trend Tracking ────────────────────────────────────────────────

async def record_trend_mention(name: str, url: str = "", source: str = ""):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO trend_mentions (name, url, source) VALUES (?, ?, ?)",
            (name, url, source),
        )
        await db.commit()


async def record_trend_mentions_batch(mentions: list[dict]):
    """Batch insert trend mentions. Each dict has: name, url, source."""
    if not mentions:
        return
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executemany(
            "INSERT INTO trend_mentions (name, url, source) VALUES (?, ?, ?)",
            [(m.get("name", ""), m.get("url", ""), m.get("source", "")) for m in mentions],
        )
        await db.commit()


async def get_trending(days: int = 7, limit: int = 15) -> list[dict]:
    """Get most mentioned tools/topics in the last N days."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """SELECT name, COUNT(*) as cnt, MAX(url) as latest_url
               FROM trend_mentions
               WHERE timestamp >= datetime('now', ?)
               GROUP BY LOWER(name)
               ORDER BY cnt DESC
               LIMIT ?""",
            (f"-{days} days", limit),
        )
        rows = await cursor.fetchall()
        return [{"name": r[0], "count": r[1], "url": r[2]} for r in rows]


# ── Health Log ────────────────────────────────────────────────────

async def log_health(level: str, message: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO health_log (level, message) VALUES (?, ?)",
            (level, message),
        )
        await db.commit()


async def get_health_logs(limit: int = 20) -> list[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT level, message, timestamp FROM health_log ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [{"level": r[0], "message": r[1], "timestamp": r[2]} for r in rows]


async def get_last_successful_scan() -> str | None:
    return await get_state("last_scan")
