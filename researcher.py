"""Web research engine — scrapes, parses RSS, GitHub trending, and uses LLM to summarize findings."""

import asyncio
import logging
import random
import re
from urllib.parse import quote_plus

import aiohttp
import feedparser
from bs4 import BeautifulSoup

try:
    import trafilatura
except ImportError:
    trafilatura = None

from config import (
    RSS_FEEDS, SEARCH_URLS, RESEARCH_TOPICS, TOPICS_PER_CYCLE,
    GITHUB_TRENDING_URL, GITHUB_TRENDING_ML_URL, CATEGORIES,
)
from llm_client import LLMClient
from database import (
    is_url_seen, mark_urls_seen, filter_unseen_urls,
    record_trend_mentions_batch, get_reports_since, get_trending,
)

logger = logging.getLogger(__name__)

# Rotate user-agents to avoid blocks
USER_AGENTS = [
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
]


class Researcher:
    """Continuously scans the web for AI-related news and tools."""

    def __init__(self, llm: LLMClient):
        self.llm = llm
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                headers={"User-Agent": random.choice(USER_AGENTS)},
                timeout=aiohttp.ClientTimeout(total=30),
            )
        return self._session

    # ── Web Fetching ──────────────────────────────────────────────

    async def _fetch_url(self, url: str) -> str | None:
        """Fetch a URL and return text content."""
        try:
            session = await self._get_session()
            async with session.get(url) as resp:
                if resp.status == 200:
                    return await resp.text()
        except Exception as e:
            logger.debug("Failed to fetch %s: %s", url, e)
        return None

    async def _extract_text(self, html: str, url: str = "") -> str:
        """Extract readable text from HTML."""
        if trafilatura:
            text = trafilatura.extract(html, include_links=False, include_comments=False)
            if text:
                return text[:4000]

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        return text[:4000]

    # ── Search Engine Scraping ────────────────────────────────────

    async def _search_web(self, query: str, max_results: int = 5) -> list[dict]:
        """Search via DuckDuckGo HTML and extract result links."""
        results = []
        search_url = random.choice(SEARCH_URLS).format(quote_plus(query))

        html = await self._fetch_url(search_url)
        if not html:
            return results

        soup = BeautifulSoup(html, "html.parser")

        # DuckDuckGo HTML results
        for link_tag in soup.select("a.result__a")[:max_results]:
            title = link_tag.get_text(strip=True)
            href = link_tag.get("href", "")
            if href and title:
                results.append({"title": title, "url": href})

        # Brave search results fallback
        if not results:
            for item in soup.select("div.snippet")[:max_results]:
                a_tag = item.find("a")
                if a_tag:
                    results.append({
                        "title": a_tag.get_text(strip=True),
                        "url": a_tag.get("href", ""),
                    })

        return results

    # ── RSS Feed Parsing ──────────────────────────────────────────

    async def _fetch_rss_feeds(self) -> list[dict]:
        """Parse RSS feeds for AI-related entries."""
        entries = []

        async def _parse_feed(url: str):
            html = await self._fetch_url(url)
            if not html:
                return
            feed = feedparser.parse(html)
            for entry in feed.entries[:10]:
                title = entry.get("title", "")
                link = entry.get("link", "")
                summary = entry.get("summary", "")[:500]
                # Filter for AI-related content
                text = f"{title} {summary}".lower()
                ai_keywords = [
                    "ai ", "artificial intelligence", "llm", "gpt", "machine learning",
                    "neural", "chatbot", "automation", "generative", "copilot",
                    "agent", "diffusion", "transformer", "openai", "anthropic",
                    "gemini", "claude", "model", "deep learning",
                ]
                if any(kw in text for kw in ai_keywords):
                    entries.append({
                        "title": title,
                        "url": link,
                        "summary": BeautifulSoup(summary, "html.parser").get_text(strip=True),
                        "source": "rss",
                    })

        await asyncio.gather(*[_parse_feed(url) for url in RSS_FEEDS], return_exceptions=True)
        return entries

    # ── GitHub Trending ───────────────────────────────────────────

    async def _fetch_github_trending(self) -> list[dict]:
        """Scrape GitHub trending repos for AI/ML projects."""
        results = []
        for url in [GITHUB_TRENDING_URL, GITHUB_TRENDING_ML_URL]:
            html = await self._fetch_url(url)
            if not html:
                continue

            soup = BeautifulSoup(html, "html.parser")
            for article in soup.select("article.Box-row")[:15]:
                h2 = article.select_one("h2")
                if not h2:
                    continue
                a_tag = h2.find("a")
                if not a_tag:
                    continue

                repo_path = a_tag.get("href", "").strip("/")
                repo_name = repo_path.replace("/", " / ") if repo_path else ""
                desc_tag = article.select_one("p")
                description = desc_tag.get_text(strip=True) if desc_tag else ""

                # Stars today
                stars_tag = article.select_one("span.d-inline-block.float-sm-right")
                stars_today = stars_tag.get_text(strip=True) if stars_tag else ""

                # Filter for AI-related repos
                text = f"{repo_name} {description}".lower()
                ai_keywords = [
                    "ai", "ml", "llm", "gpt", "machine learning", "deep learning",
                    "neural", "transformer", "diffusion", "agent", "chatbot",
                    "nlp", "computer vision", "generative", "model", "inference",
                    "rag", "embedding", "fine-tun", "lora", "pytorch", "tensorflow",
                ]
                if any(kw in text for kw in ai_keywords):
                    repo_url = f"https://github.com/{repo_path}"
                    results.append({
                        "title": repo_name,
                        "url": repo_url,
                        "summary": f"{description} ({stars_today})" if stars_today else description,
                        "source": "github_trending",
                    })

        return results

    # ── Category Detection ────────────────────────────────────────

    @staticmethod
    def detect_categories(text: str) -> list[str]:
        """Detect which categories a piece of content belongs to."""
        text_lower = text.lower()
        matched = []
        for category, keywords in CATEGORIES.items():
            if any(kw in text_lower for kw in keywords):
                matched.append(category)
        return matched or ["general"]

    # ── Research Pipeline ─────────────────────────────────────────

    async def _research_topic(self, topic: str) -> list[dict]:
        """Search and scrape content for a single topic."""
        search_results = await self._search_web(topic)

        # Filter out already-seen URLs
        urls = [r["url"] for r in search_results if r.get("url")]
        unseen = set(await filter_unseen_urls(urls))
        search_results = [r for r in search_results if r.get("url") in unseen]

        detailed = []
        for result in search_results[:3]:
            html = await self._fetch_url(result["url"])
            if html:
                text = await self._extract_text(html, result["url"])
                result["content_snippet"] = text[:2000]
            else:
                result["content_snippet"] = ""
            result["source"] = "search"
            detailed.append(result)
            await asyncio.sleep(1)  # Be polite to servers

        return detailed

    async def run_research_cycle(self) -> str:
        """Run one full research cycle and return an LLM-summarized report."""
        logger.info("Starting research cycle...")

        # Pick random subset of topics
        topics = random.sample(RESEARCH_TOPICS, min(TOPICS_PER_CYCLE, len(RESEARCH_TOPICS)))

        # Gather search results, RSS, and GitHub trending in parallel
        search_tasks = [self._research_topic(t) for t in topics]
        rss_task = self._fetch_rss_feeds()
        github_task = self._fetch_github_trending()

        all_results = await asyncio.gather(*search_tasks, rss_task, github_task, return_exceptions=True)

        # Flatten results
        raw_findings = []
        for i, result in enumerate(all_results[:-2]):
            if isinstance(result, list):
                topic = topics[i] if i < len(topics) else "unknown"
                for item in result:
                    raw_findings.append({
                        "topic": topic,
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "snippet": item.get("content_snippet", item.get("summary", "")),
                        "source": item.get("source", "search"),
                    })

        # RSS findings
        rss_results = all_results[-2]
        if isinstance(rss_results, list):
            # Filter unseen RSS URLs
            rss_urls = [item.get("url", "") for item in rss_results if item.get("url")]
            unseen_rss = set(await filter_unseen_urls(rss_urls))
            for item in rss_results:
                if item.get("url") in unseen_rss:
                    raw_findings.append({
                        "topic": "RSS Feed",
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "snippet": item.get("summary", ""),
                        "source": "rss",
                    })

        # GitHub trending findings
        github_results = all_results[-1]
        if isinstance(github_results, list):
            gh_urls = [item.get("url", "") for item in github_results if item.get("url")]
            unseen_gh = set(await filter_unseen_urls(gh_urls))
            for item in github_results:
                if item.get("url") in unseen_gh:
                    raw_findings.append({
                        "topic": "GitHub Trending",
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "snippet": item.get("summary", ""),
                        "source": "github_trending",
                    })

        if not raw_findings:
            return "No new findings in this research cycle."

        # Mark all URLs as seen
        all_urls = [f["url"] for f in raw_findings if f.get("url")]
        await mark_urls_seen(all_urls)

        # Record trend mentions for tracking
        trend_data = [
            {"name": f["title"], "url": f.get("url", ""), "source": f.get("source", "")}
            for f in raw_findings if f.get("title")
        ]
        await record_trend_mentions_batch(trend_data)

        # Build context for LLM
        findings_text = ""
        for i, f in enumerate(raw_findings[:25], 1):
            findings_text += f"\n--- Finding {i} ---\n"
            findings_text += f"Topic: {f['topic']}\n"
            findings_text += f"Title: {f['title']}\n"
            findings_text += f"URL: {f['url']}\n"
            findings_text += f"Source: {f['source']}\n"
            snippet = f['snippet'][:800] if f['snippet'] else 'N/A'
            findings_text += f"Content: {snippet}\n"

        prompt = [
            {
                "role": "system",
                "content": (
                    "You are an AI research analyst. Analyze the following raw web research "
                    "findings about new AI tools, apps, and automation. Create a concise, "
                    "well-structured report highlighting the MOST interesting and NEW discoveries. "
                    "Focus on:\n"
                    "1. New AI web apps or mobile apps\n"
                    "2. New AI automation tools or workflows\n"
                    "3. Significant AI model releases or updates\n"
                    "4. Trending open-source AI projects (especially from GitHub)\n"
                    "5. AI coding tools and developer updates\n\n"
                    "For each item, include a category tag like [Apps], [Models], [Coding], "
                    "[Automation], [Open Source], [Image/Video].\n\n"
                    "Format the report for Telegram (use minimal markdown, keep it readable). "
                    "Include URLs for the most notable items. "
                    "Skip anything that seems outdated or irrelevant. "
                    "Keep the total report under 3000 characters."
                ),
            },
            {
                "role": "user",
                "content": f"Here are the raw findings from this research cycle:\n{findings_text}",
            },
        ]

        report = await self.llm.chat(prompt, max_tokens=2048, temperature=0.5)
        logger.info("Research cycle complete. Report length: %d chars", len(report))
        return report

    async def research_custom_query(self, query: str) -> str:
        """Research a specific user-requested topic."""
        results = await self._research_topic(query)

        if not results:
            return f"Could not find results for: {query}"

        findings_text = ""
        for i, r in enumerate(results, 1):
            findings_text += f"\n--- Result {i} ---\n"
            findings_text += f"Title: {r.get('title', 'N/A')}\n"
            findings_text += f"URL: {r.get('url', 'N/A')}\n"
            snippet = r.get("content_snippet", "")[:1000]
            findings_text += f"Content: {snippet}\n"

        prompt = [
            {
                "role": "system",
                "content": (
                    "You are a helpful AI research assistant. Summarize the following "
                    "search results into a clear, concise answer. Include relevant URLs. "
                    "Format for Telegram readability. Keep under 2000 characters."
                ),
            },
            {"role": "user", "content": f"Query: {query}\n\nResults:\n{findings_text}"},
        ]

        return await self.llm.chat(prompt, max_tokens=1500, temperature=0.5)

    async def generate_digest(self, since: str) -> str:
        """Generate a digest summary of all reports since a timestamp."""
        reports = await get_reports_since(since)
        if not reports:
            return "No research reports found for the digest period."

        trending = await get_trending(days=7, limit=10)
        trends_text = ""
        if trending:
            trends_text = "\n\nTrending topics this week:\n"
            for t in trending:
                trends_text += f"- {t['name']} (mentioned {t['count']}x)\n"

        reports_text = ""
        for i, r in enumerate(reports[:10], 1):
            reports_text += f"\n--- Report {i} ({r['timestamp']}) ---\n"
            reports_text += r["report"][:1000] + "\n"

        prompt = [
            {
                "role": "system",
                "content": (
                    "You are an AI research digest writer. Summarize the following research reports "
                    "into a single concise DIGEST highlighting the top discoveries and trends. "
                    "Deduplicate items that appear in multiple reports. "
                    "Include a 'Top Trends' section at the end. "
                    "Format for Telegram. Keep under 3500 characters."
                ),
            },
            {
                "role": "user",
                "content": f"Research reports to summarize:\n{reports_text}{trends_text}",
            },
        ]

        return await self.llm.chat(prompt, max_tokens=2048, temperature=0.4)

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
