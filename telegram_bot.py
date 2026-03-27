"""Telegram bot — sends research updates and responds to user commands."""

import logging
import html as html_module
from telegram import Update, BotCommand
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_IDS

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
        self._research_callback = None  # called when user sends /research <query>
        self._ask_callback = None       # called when user sends a free-text message
        self._status_callback = None    # called when user sends /status

    def set_callbacks(self, research_cb=None, ask_cb=None, status_cb=None):
        """Register callbacks from the main agent."""
        self._research_callback = research_cb
        self._ask_callback = ask_cb
        self._status_callback = status_cb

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
        ])

        logger.info("Telegram bot initialized")

    def _is_authorized(self, chat_id: str) -> bool:
        """Check if the chat is authorized."""
        if not TELEGRAM_CHAT_IDS:
            return True  # No restriction if no chat IDs configured
        return str(chat_id) in TELEGRAM_CHAT_IDS

    # ── Command Handlers ──────────────────────────────────────────

    async def _cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            await update.message.reply_text("Unauthorized.")
            return
        await update.message.reply_text(
            "🤖 *AI Research Agent Active*\n\n"
            "I continuously scan the web for new AI tools, apps, and automation news.\n\n"
            "Commands:\n"
            "/help - Show all commands\n"
            "/status - Agent status\n"
            "/research <query> - Research a specific topic\n"
            "/model - Current LLM model\n"
            "/force\\_scan - Trigger immediate scan\n\n"
            "Or just send me a message and I'll research it!",
            parse_mode="Markdown",
        )

    async def _cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        await update.message.reply_text(
            "📋 *Available Commands:*\n\n"
            "/research <topic> - Deep research on a specific topic\n"
            "/status - Show agent status (uptime, model, last scan)\n"
            "/model - Show current LLM model being used\n"
            "/force\\_scan - Trigger an immediate research cycle\n"
            "/help - Show this message\n\n"
            "💬 You can also send any text message and I'll research it for you!",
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
        # This will be populated by the status callback
        if self._status_callback:
            status = await self._status_callback()
            await update.message.reply_text(status, parse_mode="Markdown")

    async def _cmd_force_scan(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if not self._is_authorized(update.effective_chat.id):
            return
        await update.message.reply_text("⚡ Triggering immediate research scan...")
        if self._ask_callback:
            # Signal the agent to run a scan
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

    async def broadcast(self, text: str):
        """Send a message to all configured chat IDs."""
        for chat_id in TELEGRAM_CHAT_IDS:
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
