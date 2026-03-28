"""Main AI Research Agent — orchestrates research, LLM, Telegram, and scheduling."""

import asyncio
import logging
import signal
import sys
import time
from datetime import datetime, timezone, timedelta

from config import RESEARCH_INTERVAL_MINUTES, LOG_LEVEL, DAILY_DIGEST_HOUR, HEALTH_ALERT_HOURS
from llm_client import LLMClient
from researcher import Researcher
from telegram_bot import TelegramBot
from database import (
    init_db, save_report, get_report_count, set_state, get_state,
    log_health, get_last_successful_scan,
)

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


class HealthLoggingHandler(logging.Handler):
    """Captures WARNING+ logs into the database for the /logs command."""

    def __init__(self):
        super().__init__(level=logging.WARNING)
        self._queue: list[tuple[str, str]] = []
        self._task: asyncio.Task | None = None

    def emit(self, record):
        self._queue.append((record.levelname, self.format(record)))

    async def flush_to_db(self):
        """Periodically flush queued log entries to the database."""
        while True:
            if self._queue:
                batch = self._queue[:]
                self._queue.clear()
                for level, msg in batch:
                    try:
                        await log_health(level, msg[:500])
                    except Exception:
                        pass
            await asyncio.sleep(10)

    def start(self, loop):
        self._task = loop.create_task(self.flush_to_db())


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
        self._health_handler = HealthLoggingHandler()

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
            f"📡 Sources: Web Search + RSS + GitHub Trending\n"
        )

    async def _handle_research(self, query: str) -> str:
        """Handle a user-requested research query."""
        return await self.researcher.research_custom_query(query)

    async def _handle_ask(self, message: str) -> str | None:
        """Handle free-text or special commands."""
        if message == "__FORCE_SCAN__":
            self._force_scan_event.set()
            return None
        return await self.researcher.research_custom_query(message)

    async def _handle_digest(self) -> str:
        """Generate a digest of recent reports (last 24 hours)."""
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
        return await self.researcher.generate_digest(since)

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

                    # Detect categories in the report for filtered broadcasting
                    categories = self.researcher.detect_categories(report)

                    # Send to Telegram (respects user notification preferences)
                    header = (
                        f"📡 *AI Research Update*\n"
                        f"🕐 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n"
                        f"🧠 Model: `{self.llm.current_model}`\n"
                        f"🏷 Categories: {', '.join(categories)}\n\n"
                    )
                    await self.telegram.broadcast(header + report, categories=categories)

                self._scan_count += 1
                self._last_scan = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                await set_state("last_scan", self._last_scan)
                await set_state("scan_count", str(self._scan_count))

            except Exception as e:
                logger.error("Research loop error: %s", e, exc_info=True)
                await log_health("ERROR", f"Research loop error: {e}")
                await asyncio.sleep(60)

    async def _digest_loop(self):
        """Send a daily digest at the configured hour (UTC)."""
        while self._running:
            try:
                now = datetime.now(timezone.utc)
                # Calculate next digest time
                next_digest = now.replace(hour=DAILY_DIGEST_HOUR, minute=0, second=0, microsecond=0)
                if now >= next_digest:
                    next_digest += timedelta(days=1)

                wait_seconds = (next_digest - now).total_seconds()
                logger.info("Next daily digest in %.0f seconds (%s UTC)", wait_seconds, next_digest.strftime("%H:%M"))

                await asyncio.sleep(wait_seconds)
                if not self._running:
                    break

                logger.info("Generating daily digest...")
                since = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
                digest = await self.researcher.generate_digest(since)

                if digest and not digest.startswith("No research reports"):
                    header = (
                        f"📋 *Daily AI Digest*\n"
                        f"🕐 {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}\n\n"
                    )
                    await self.telegram.broadcast(header + digest)
                    logger.info("Daily digest sent")

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Digest loop error: %s", e, exc_info=True)
                await asyncio.sleep(3600)

    async def _health_monitor_loop(self):
        """Monitor agent health and alert if scans stop working."""
        while self._running:
            try:
                await asyncio.sleep(HEALTH_ALERT_HOURS * 3600)
                if not self._running:
                    break

                last_scan = await get_last_successful_scan()
                if last_scan:
                    try:
                        last_dt = datetime.strptime(last_scan, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc)
                        hours_since = (datetime.now(timezone.utc) - last_dt).total_seconds() / 3600
                        if hours_since > HEALTH_ALERT_HOURS:
                            await log_health("WARNING", f"No successful scan in {hours_since:.1f} hours")
                            await self.telegram.broadcast(
                                f"⚠️ *Health Alert*\n\n"
                                f"No successful research scan in {hours_since:.1f} hours.\n"
                                f"Last scan: {last_scan}\n"
                                f"Use /logs to view recent errors."
                            )
                    except ValueError:
                        pass

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("Health monitor error: %s", e, exc_info=True)
                await asyncio.sleep(3600)

    async def run(self):
        """Main entry point — start the agent."""
        import os
        os.makedirs("logs", exist_ok=True)
        os.makedirs("data", exist_ok=True)

        logger.info("=" * 60)
        logger.info("AI Research Agent starting up...")
        logger.info("=" * 60)

        # Set up health logging handler
        logging.getLogger().addHandler(self._health_handler)
        self._health_handler.start(asyncio.get_event_loop())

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
            digest_cb=self._handle_digest,
        )
        await self.telegram.setup()
        await self.telegram.start_polling()

        # Notify on startup
        await self.telegram.broadcast(
            "🚀 *AI Research Agent Started!*\n\n"
            f"🧠 Model: `{self.llm.current_model}`\n"
            f"⏰ Scan interval: {RESEARCH_INTERVAL_MINUTES} minutes\n"
            f"📡 Sources: Web + RSS + GitHub Trending\n"
            f"📋 Daily digest at {DAILY_DIGEST_HOUR}:00 UTC\n"
            f"🏥 Health alerts after {HEALTH_ALERT_HOURS}h inactivity\n\n"
            "Send /help to see all commands."
        )

        logger.info("Agent is live. Starting research, digest, and health loops...")

        # Run all loops concurrently
        try:
            await asyncio.gather(
                self._research_loop(),
                self._digest_loop(),
                self._health_monitor_loop(),
            )
        except asyncio.CancelledError:
            logger.info("Agent loops cancelled")

    async def shutdown(self):
        """Graceful shutdown."""
        logger.info("Shutting down agent...")
        self._running = False
        self._force_scan_event.set()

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
