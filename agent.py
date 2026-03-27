"""Main AI Research Agent — orchestrates research, LLM, Telegram, and scheduling."""

import asyncio
import logging
import signal
import sys
import time
from datetime import datetime, timezone

from config import RESEARCH_INTERVAL_MINUTES, LOG_LEVEL
from llm_client import LLMClient
from researcher import Researcher
from telegram_bot import TelegramBot
from database import init_db, save_report, get_report_count, set_state, get_state

# ── Logging Setup ─────────────────────────────────────────────────

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/agent.log", mode="a"),
    ],
)
logger = logging.getLogger("agent")


class AIResearchAgent:
    """The main agent that ties everything together."""

    def __init__(self):
        self.llm = LLMClient()
        self.researcher = Researcher(self.llm)
        self.telegram = TelegramBot()
        self._start_time = time.time()
        self._last_scan: str = "Never"
        self._scan_count = 0
        self._running = True
        self._force_scan_event = asyncio.Event()

    async def _get_status(self) -> str:
        """Build a status string for the /status command."""
        uptime_seconds = int(time.time() - self._start_time)
        hours, remainder = divmod(uptime_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        report_count = await get_report_count()

        return (
            f"🤖 *AI Research Agent Status*\n\n"
            f"⏱ Uptime: {hours}h {minutes}m {seconds}s\n"
            f"🧠 Current Model: `{self.llm.current_model}`\n"
            f"📊 Reports Generated: {report_count}\n"
            f"🔄 Scans This Session: {self._scan_count}\n"
            f"🕐 Last Scan: {self._last_scan}\n"
            f"⏰ Scan Interval: {RESEARCH_INTERVAL_MINUTES} min\n"
        )

    async def _handle_research(self, query: str) -> str:
        """Handle a user-requested research query."""
        return await self.researcher.research_custom_query(query)

    async def _handle_ask(self, message: str) -> str | None:
        """Handle free-text or special commands."""
        if message == "__FORCE_SCAN__":
            self._force_scan_event.set()
            return None  # The scan loop will broadcast results
        return await self.researcher.research_custom_query(message)

    async def _research_loop(self):
        """Continuous research loop — runs every RESEARCH_INTERVAL_MINUTES."""
        while self._running:
            try:
                # Wait for interval or force-scan signal
                try:
                    await asyncio.wait_for(
                        self._force_scan_event.wait(),
                        timeout=RESEARCH_INTERVAL_MINUTES * 60,
                    )
                    self._force_scan_event.clear()
                    logger.info("Force scan triggered")
                except asyncio.TimeoutError:
                    pass  # Normal interval elapsed

                if not self._running:
                    break

                logger.info("Running scheduled research cycle...")
                report = await self.researcher.run_research_cycle()

                if report and not report.startswith("No new findings"):
                    # Save to database
                    await save_report(report, self.llm.current_model)

                    # Send to Telegram
                    header = f"📡 *AI Research Update*\n🕐 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n🧠 Model: `{self.llm.current_model}`\n\n"
                    await self.telegram.broadcast(header + report)

                self._scan_count += 1
                self._last_scan = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                await set_state("last_scan", self._last_scan)
                await set_state("scan_count", str(self._scan_count))

            except Exception as e:
                logger.error("Research loop error: %s", e, exc_info=True)
                await asyncio.sleep(60)  # Wait a bit before retrying

    async def run(self):
        """Main entry point — start the agent."""
        import os
        os.makedirs("logs", exist_ok=True)
        os.makedirs("data", exist_ok=True)

        logger.info("=" * 60)
        logger.info("AI Research Agent starting up...")
        logger.info("=" * 60)

        # Initialize database
        await init_db()

        # Restore state
        last_scan = await get_state("last_scan")
        if last_scan:
            self._last_scan = last_scan

        # Setup Telegram bot with callbacks
        self.telegram.set_callbacks(
            research_cb=self._handle_research,
            ask_cb=self._handle_ask,
            status_cb=self._get_status,
        )
        await self.telegram.setup()
        await self.telegram.start_polling()

        # Notify on startup
        await self.telegram.broadcast(
            "🚀 *AI Research Agent Started!*\n\n"
            f"🧠 Model: `{self.llm.current_model}`\n"
            f"⏰ Scan interval: {RESEARCH_INTERVAL_MINUTES} minutes\n"
            f"📡 Continuous web scanning active\n\n"
            "Send /help to see available commands."
        )

        logger.info("Agent is live. Starting research loop...")

        # Run research loop
        try:
            await self._research_loop()
        except asyncio.CancelledError:
            logger.info("Research loop cancelled")

    async def shutdown(self):
        """Graceful shutdown."""
        logger.info("Shutting down agent...")
        self._running = False
        self._force_scan_event.set()  # Unblock the wait

        await self.telegram.broadcast("🔴 AI Research Agent shutting down...")
        await self.telegram.stop()
        await self.researcher.close()
        await self.llm.close()
        logger.info("Agent shutdown complete.")


def main():
    agent = AIResearchAgent()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    # Handle shutdown signals
    def signal_handler(sig, frame):
        logger.info("Received signal %s, shutting down...", sig)
        loop.create_task(agent.shutdown())

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        loop.run_until_complete(agent.run())
    except KeyboardInterrupt:
        loop.run_until_complete(agent.shutdown())
    finally:
        loop.close()


if __name__ == "__main__":
    main()
