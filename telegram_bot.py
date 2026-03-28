"""Telegram bot — sends research updates and responds to user commands."""

import io
import logging
import html as html_module
from datetime import datetime, timezone
from telegram import Update, BotCommand
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS, CATEGORIES
from database import (
    save_bookmark, get_bookmarks, delete_bookmark,
    get_user_prefs, set_user_pref, get_all_user_prefs,
    get_trending, get_health_logs, export_reports,
)

logger = logging.getLogger(__name__)

# Max Telegram message length
MAX_MSG_LEN = 4096


def _truncate(text: str, limit: int = MAX_MSG_LEN) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 20] + "\n\n... [truncated]"


class TelegramBot:
    """Handles Telegram communication — both sending updates and receiving commands."""

    def __init__(self):
        self.app: Application | None = None
        self._research_callback = None
        self._ask_callback = None
        self._status_callback = None
        self._digest_callback = None

    def set_callbacks(self, research_cb=None, ask_cb=None, status_cb=None, digest_cb=None):
        """Register callbacks from the main agent."""
        self._research_callback = research_cb
        self._ask_callback = ask_cb
        self._status_callback = status_cb
        self._digest_callback = digest_cb

    async def setup(self):
        """Initialize the bot application."""
        self.app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()

        # Register handlers
        self.app.add_handler(CommandHandler("start", self._cmd_start))
        self.app.add_handler(CommandHandler("help", self._cmd_help))
        self.app.add_handler(CommandHandler("status", self._cmd_status))
        self.app.add_handler(CommandHandler("research", self._cmd_research))
        self.app.add_handler(CommandHandler("model", self._cmd_model))
        self.app.add_handler(CommandHandler("force_scan", self._cmd_force_scan))
        self.app.add_handler(CommandHandler("save", self._cmd_save))
        self.app.add_handler(CommandHandler("saved", self._cmd_saved))
        self.app.add_handler(CommandHandler("unsave", self._cmd_unsave))
        self.app.add_handler(CommandHandler("quiet", self._cmd_quiet))
        self.app.add_handler(CommandHandler("resume", self._cmd_resume))
        self.app.add_handler(CommandHandler("subscribe", self._cmd_subscribe))
        self.app.add_handler(CommandHandler("unsubscribe", self._cmd_unsubscribe))
        self.app.add_handler(CommandHandler("categories", self._cmd_categories))
        self.app.add_handler(CommandHandler("trends", self._cmd_trends))
        self.app.add_handler(CommandHandler("digest", self._cmd_digest))
        self.app.add_handler(CommandHandler("export", self._cmd_export))
        self.app.add_handler(CommandHandler("logs", self._cmd_logs))
        self.app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_message)
        )

        # Set bot commands menu
        await self.app.bot.set_my_commands([
            BotCommand("start", "Start the bot"),
            BotCommand("help", "Show available commands"),
            BotCommand("status", "Show agent status"),
            BotCommand("research", "Research a topic: /research <query>"),
            BotCommand("model", "Show current LLM model"),
            BotCommand("force_scan", "Trigger an immediate research scan"),
            BotCommand("save", "Bookmark: /save <title> | <url>"),
            BotCommand("saved", "View your bookmarks"),
            BotCommand("trends", "Show trending AI topics"),
            BotCommand("digest", "Get a digest of recent reports"),
            BotCommand("subscribe", "Subscribe to categories"),
            BotCommand("quiet", "Pause notifications"),
            BotCommand("resume", "Resume notifications"),
            BotCommand("export", "Export recent reports"),
            BotCommand("logs", "View recent agent logs"),
        ])

        logger.info("Telegram bot initialized")

    def _is_authorized(self, chat_id: str) -> bool:
        """Check if the chat is authorized."""
        if not TELEGRAM_CHAT_IDS:
            return True
        return str(chat_id) in TELEGRAM_CHAT_IDS

    # ── Core Commands ─────────────────────────────────────────────

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            await update.message.reply_text("Unauthorized.")
            return
        await update.message.reply_text(
            "🤖 *AI Research Agent Active*\n\n"
            "I continuously scan the web for new AI tools, apps, and automation news.\n\n"
            "Send /help to see all commands!",
            parse_mode="Markdown",
        )

    async def _cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        await update.message.reply_text(
            "📋 *Available Commands:*\n\n"
            "*Research*\n"
            "/research <topic> — Deep research on a topic\n"
            "/force\\_scan — Trigger immediate research cycle\n"
            "/digest — Get a digest of recent findings\n"
            "/trends — Show trending AI topics this week\n\n"
            "*Bookmarks*\n"
            "/save <title> | <url> — Save a bookmark\n"
            "/saved — View your bookmarks\n"
            "/unsave <id> — Remove a bookmark\n\n"
            "*Notifications*\n"
            "/quiet — Pause broadcast notifications\n"
            "/resume — Resume notifications\n"
            "/subscribe <category> — Subscribe to a category\n"
            "/unsubscribe <category> — Unsubscribe from a category\n"
            "/categories — List available categories\n\n"
            "*System*\n"
            "/status — Agent uptime, model, scan count\n"
            "/model — Current LLM model\n"
            "/export — Export recent reports as file\n"
            "/logs — View recent agent logs\n"
            "/help — Show this message\n\n"
            "💬 Or just send any text and I'll research it!",
            parse_mode="Markdown",
        )

    async def _cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        if self._status_callback:
            status = await self._status_callback()
            await update.message.reply_text(status, parse_mode="Markdown")
        else:
            await update.message.reply_text("Agent is running.")

    async def _cmd_research(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        query = " ".join(context.args) if context.args else ""
        if not query:
            await update.message.reply_text("Usage: /research <your query>")
            return

        await update.message.reply_text(f"🔍 Researching: {query}\nPlease wait...")

        if self._research_callback:
            result = await self._research_callback(query)
            await self.send_message(
                str(update.effective_chat.id),
                f"📊 *Research Results:*\n\n{result}",
            )
        else:
            await update.message.reply_text("Research engine not available.")

    async def _cmd_model(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        if self._status_callback:
            status = await self._status_callback()
            await update.message.reply_text(status, parse_mode="Markdown")

    async def _cmd_force_scan(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        await update.message.reply_text("⚡ Triggering immediate research scan...")
        if self._ask_callback:
            result = await self._ask_callback("__FORCE_SCAN__")
            if result:
                await self.send_message(str(update.effective_chat.id), result)

    async def _handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle free-text messages — research whatever the user asks."""
        if not self._is_authorized(update.effective_chat.id):
            return

        user_text = update.message.text.strip()
        if not user_text:
            return

        await update.message.reply_text("🔍 Let me look into that...")

        if self._research_callback:
            result = await self._research_callback(user_text)
            await self.send_message(
                str(update.effective_chat.id),
                f"📊 *Results:*\n\n{result}",
            )
        else:
            await update.message.reply_text("Research engine not initialized yet.")

    # ── Bookmark Commands ─────────────────────────────────────────

    async def _cmd_save(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        text = " ".join(context.args) if context.args else ""
        if not text:
            await update.message.reply_text(
                "Usage: /save <title> | <url>\n"
                "Example: /save Cool AI Tool | https://example.com"
            )
            return

        parts = text.split("|", 1)
        title = parts[0].strip()
        url = parts[1].strip() if len(parts) > 1 else ""

        await save_bookmark(str(update.effective_chat.id), title, url)
        await update.message.reply_text(f"🔖 Saved: {title}")

    async def _cmd_saved(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        bookmarks = await get_bookmarks(str(update.effective_chat.id))
        if not bookmarks:
            await update.message.reply_text("📭 No bookmarks yet. Use /save to add one!")
            return

        text = "🔖 *Your Bookmarks:*\n\n"
        for b in bookmarks:
            line = f"*{b['id']}.* {b['title']}"
            if b["url"]:
                line += f"\n   {b['url']}"
            line += f"\n   _{b['timestamp']}_\n\n"
            text += line

        text += "Use /unsave <id> to remove a bookmark."
        await self.send_message(str(update.effective_chat.id), _truncate(text))

    async def _cmd_unsave(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        if not context.args:
            await update.message.reply_text("Usage: /unsave <bookmark\\_id>")
            return
        try:
            bookmark_id = int(context.args[0])
        except ValueError:
            await update.message.reply_text("Invalid bookmark ID.")
            return

        deleted = await delete_bookmark(str(update.effective_chat.id), bookmark_id)
        if deleted:
            await update.message.reply_text(f"🗑 Bookmark #{bookmark_id} removed.")
        else:
            await update.message.reply_text("Bookmark not found.")

    # ── Notification Preference Commands ──────────────────────────

    async def _cmd_quiet(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        await set_user_pref(str(update.effective_chat.id), notifications_enabled=0)
        await update.message.reply_text(
            "🔇 Notifications paused. You'll still receive replies to your commands.\n"
            "Use /resume to turn them back on."
        )

    async def _cmd_resume(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        await set_user_pref(str(update.effective_chat.id), notifications_enabled=1)
        await update.message.reply_text("🔔 Notifications resumed!")

    async def _cmd_subscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        if not context.args:
            await update.message.reply_text(
                "Usage: /subscribe <category>\n"
                f"Available: {', '.join(CATEGORIES.keys())}\n"
                "Use 'all' to subscribe to everything."
            )
            return

        category = context.args[0].lower()
        if category == "all":
            await set_user_pref(str(update.effective_chat.id), subscribed_categories="all")
            await update.message.reply_text("📬 Subscribed to all categories!")
            return

        if category not in CATEGORIES:
            await update.message.reply_text(
                f"Unknown category. Available: {', '.join(CATEGORIES.keys())}"
            )
            return

        prefs = await get_user_prefs(str(update.effective_chat.id))
        current = prefs["subscribed_categories"]
        cats = set(current.split(",")) if current else set()
        cats.discard("")
        cats.add(category)
        await set_user_pref(str(update.effective_chat.id), subscribed_categories=",".join(cats))
        await update.message.reply_text(f"📬 Subscribed to: {category}")

    async def _cmd_unsubscribe(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        if not context.args:
            await update.message.reply_text("Usage: /unsubscribe <category>")
            return

        category = context.args[0].lower()
        prefs = await get_user_prefs(str(update.effective_chat.id))
        current = prefs["subscribed_categories"]
        cats = set(current.split(",")) if current else set()
        cats.discard("")
        cats.discard(category)
        new_val = ",".join(cats) if cats else ""
        await set_user_pref(str(update.effective_chat.id), subscribed_categories=new_val)
        await update.message.reply_text(f"📭 Unsubscribed from: {category}")

    async def _cmd_categories(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return

        prefs = await get_user_prefs(str(update.effective_chat.id))
        subscribed = prefs["subscribed_categories"]

        text = "📂 *Available Categories:*\n\n"
        for cat, keywords in CATEGORIES.items():
            is_sub = "✅" if (subscribed == "all" or cat in subscribed) else "⬜"
            text += f"{is_sub} *{cat}* — {', '.join(keywords[:3])}...\n"

        text += "\nUse /subscribe <category> to subscribe."
        await update.message.reply_text(text, parse_mode="Markdown")

    # ── Trends Command ────────────────────────────────────────────

    async def _cmd_trends(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return

        days = 7
        if context.args:
            try:
                days = int(context.args[0])
            except ValueError:
                pass

        trending = await get_trending(days=days, limit=15)
        if not trending:
            await update.message.reply_text("📊 No trend data yet. Wait for a few research cycles!")
            return

        text = f"📈 *Trending AI Topics (last {days} days):*\n\n"
        for i, t in enumerate(trending, 1):
            medal = "🥇" if i == 1 else "🥈" if i == 2 else "🥉" if i == 3 else f"{i}."
            text += f"{medal} *{t['name'][:60]}*"
            if t["count"] > 1:
                text += f" — mentioned {t['count']}x"
            if t["url"]:
                text += f"\n   {t['url']}"
            text += "\n\n"

        await self.send_message(str(update.effective_chat.id), _truncate(text))

    # ── Digest Command ────────────────────────────────────────────

    async def _cmd_digest(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return

        await update.message.reply_text("📝 Generating digest, please wait...")

        if self._digest_callback:
            result = await self._digest_callback()
            await self.send_message(
                str(update.effective_chat.id),
                f"📋 *Research Digest:*\n\n{result}",
            )
        else:
            await update.message.reply_text("Digest not available.")

    # ── Export Command ────────────────────────────────────────────

    async def _cmd_export(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return

        limit = 50
        if context.args:
            try:
                limit = int(context.args[0])
            except ValueError:
                pass

        reports = await export_reports(limit=limit)
        if not reports:
            await update.message.reply_text("📭 No reports to export.")
            return

        # Build text file
        content = "AI Research Agent — Report Export\n"
        content += f"Exported: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
        content += f"Reports: {len(reports)}\n"
        content += "=" * 60 + "\n\n"

        for r in reports:
            content += f"--- {r['timestamp']} (Model: {r['model']}) ---\n"
            content += r["report"] + "\n\n"

        # Send as file
        file_bytes = content.encode("utf-8")
        await update.message.reply_document(
            document=io.BytesIO(file_bytes),
            filename=f"ai_research_export_{datetime.now(timezone.utc).strftime('%Y%m%d')}.txt",
            caption=f"📄 Exported {len(reports)} reports.",
        )

    # ── Logs Command ──────────────────────────────────────────────

    async def _cmd_logs(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return

        logs = await get_health_logs(limit=15)
        if not logs:
            await update.message.reply_text("✅ No issues logged. Agent is healthy!")
            return

        text = "🔍 *Recent Agent Logs:*\n\n"
        for log in logs:
            icon = "🔴" if log["level"] == "ERROR" else "🟡" if log["level"] == "WARNING" else "ℹ️"
            text += f"{icon} [{log['level']}] {log['timestamp']}\n{log['message'][:150]}\n\n"

        await self.send_message(str(update.effective_chat.id), _truncate(text))

    # ── Outbound Messages ─────────────────────────────────────────

    async def send_message(self, chat_id: str, text: str, parse_mode: str = "Markdown"):
        """Send a message to a specific chat."""
        if not self.app:
            logger.error("Bot not initialized, can't send message")
            return

        text = _truncate(text)
        try:
            await self.app.bot.send_message(
                chat_id=int(chat_id),
                text=text,
                parse_mode=parse_mode,
                disable_web_page_preview=True,
            )
        except Exception as e:
            logger.warning("Failed to send with Markdown, retrying plain: %s", e)
            try:
                await self.app.bot.send_message(
                    chat_id=int(chat_id),
                    text=text,
                    disable_web_page_preview=True,
                )
            except Exception as e2:
                logger.error("Failed to send message to %s: %s", chat_id, e2)

    async def broadcast(self, text: str, categories: list[str] | None = None):
        """Send a message to all configured chat IDs, respecting notification preferences."""
        all_prefs = await get_all_user_prefs()

        for chat_id in TELEGRAM_CHAT_IDS:
            prefs = all_prefs.get(chat_id, {})

            # Check if notifications are enabled
            if not prefs.get("notifications_enabled", True):
                continue

            # Check category subscription filtering
            if categories and prefs.get("subscribed_categories"):
                subscribed = prefs["subscribed_categories"]
                if subscribed != "all":
                    sub_cats = set(subscribed.split(","))
                    if not sub_cats.intersection(set(categories)):
                        continue

            await self.send_message(chat_id, text)

    async def start_polling(self):
        """Start the bot polling loop."""
        if self.app:
            await self.app.initialize()
            await self.app.start()
            await self.app.updater.start_polling(drop_pending_updates=True)
            logger.info("Telegram bot polling started")

    async def stop(self):
        """Stop the bot."""
        if self.app:
            await self.app.updater.stop()
            await self.app.stop()
            await self.app.shutdown()
            logger.info("Telegram bot stopped")
