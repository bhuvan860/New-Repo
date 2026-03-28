"""Web research engine — uses Firecrawl for search/scrape, parses RSS, and uses LLM to summarize findings."""

import asyncio
import logging
import random
import re
from urllib.parse import quote_plus

import aiohttp
import feedparser
from bs4 import BeautifulSoup

try:
    from firecrawl import FirecrawlApp
except ImportError:
    FirecrawlApp = None

try:
    import trafilatura
except ImportError:
    trafilatura = None

from config import FIRECRAWL_API_KEY, RSS_FEEDS, SEARCH_URLS, RESEARCH_TOPICS, TOPICS_PER_CYCLE
from llm_client import LLMClient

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
        self._firecrawl: FirecrawlApp | None = None
        if FirecrawlApp and FIRECRAWL_API_KEY:
            self._firecrawl = FirecrawlApp(api_key=FIRECRAWL_API_KEY)
            logger.info("Firecrawl initialized — using as primary search/scrape engine")
        else:
            logger.warning("Firecrawl not available — falling back to basic web scraping")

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

    # ── Firecrawl Search & Scrape ────────────────────────────────

    async def _firecrawl_search(self, query: str, max_results: int = 5) -> list[dict]:
        """Search using Firecrawl and return results with markdown content."""
        if not self._firecrawl:
            return []

        try:
            response = await asyncio.to_thread(
                self._firecrawl.search,
                query,
                params={"limit": max_results, "scrapeOptions": {"formats": ["markdown"]}},
            )

            results = []
            items = response.get("data", []) if isinstance(response, dict) else response
            for item in items:
                if isinstance(item, dict):
                    results.append({
                        "title": item.get("title", item.get("metadata", {}).get("title", "")),
                        "url": item.get("url", ""),
                        "content_snippet": item.get("markdown", item.get("content", ""))[:2000],
                    })
                else:
                    results.append({
                        "title": getattr(item, "title", "") or getattr(item, "metadata", {}).get("title", ""),
                        "url": getattr(item, "url", ""),
                        "content_snippet": (getattr(item, "markdown", "") or getattr(item, "content", ""))[:2000],
                    })
            logger.info("Firecrawl search returned %d results for: %s", len(results), query)
            return results

        except Exception as e:
            logger.warning("Firecrawl search failed for '%s': %s", query, e)
            return []

    async def _firecrawl_scrape(self, url: str) -> str:
        """Scrape a single URL using Firecrawl and return markdown content."""
        if not self._firecrawl:
            return ""

        try:
            response = await asyncio.to_thread(
                self._firecrawl.scrape_url,
                url,
                params={"formats": ["markdown"]},
            )

            if isinstance(response, dict):
                return (response.get("markdown", "") or response.get("content", ""))[:4000]
            return (getattr(response, "markdown", "") or getattr(response, "content", ""))[:4000]

        except Exception as e:
            logger.debug("Firecrawl scrape failed for %s: %s", url, e)
            return ""

    # ── Search Engine Scraping (fallback) ─────────────────────────

    async def _search_web_fallback(self, query: str, max_results: int = 5) -> list[dict]:
        """Fallback: search via DuckDuckGo/Brave HTML scraping."""
        results = []
        search_url = random.choice(SEARCH_URLS).format(quote_plus(query))

        html = await self._fetch_url(search_url)
        if not html:
            return results

        soup = BeautifulSoup(html, "html.parser")

        for link_tag in soup.select("a.result__a")[:max_results]:
            title = link_tag.get_text(strip=True)
            href = link_tag.get("href", "")
            if href and title:
                results.append({"title": title, "url": href})

        if not results:
            for item in soup.select("div.snippet")[:max_results]:
                a_tag = item.find("a")
                if a_tag:
                    results.append({
                        "title": a_tag.get_text(strip=True),
                        "url": a_tag.get("href", ""),
                    })

        return results

    async def _search_web(self, query: str, max_results: int = 5) -> list[dict]:
        """Search the web — uses Firecrawl if available, otherwise falls back to scraping."""
        if self._firecrawl:
            results = await self._firecrawl_search(query, max_results)
            if results:
                return results
            logger.info("Firecrawl returned no results, falling back to scraping")

        return await self._search_web_fallback(query, max_results)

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
                    })

        await asyncio.gather(*[_parse_feed(url) for url in RSS_FEEDS], return_exceptions=True)
        return entries

    # ── Research Pipeline ─────────────────────────────────────────

    async def _research_topic(self, topic: str) -> list[dict]:
        """Search and scrape content for a single topic."""
        search_results = await self._search_web(topic)
        detailed = []

        for result in search_results[:3]:
            # Firecrawl search already includes content — skip re-scraping
            if result.get("content_snippet"):
                detailed.append(result)
                continue

            # Fallback: scrape with Firecrawl or basic HTTP
            if self._firecrawl:
                text = await self._firecrawl_scrape(result["url"])
            else:
                html = await self._fetch_url(result["url"])
                text = await self._extract_text(html, result["url"]) if html else ""

            result["content_snippet"] = text[:2000]
            detailed.append(result)
            await asyncio.sleep(1)  # Be polite to servers

        return detailed

    async def run_research_cycle(self) -> str:
        """Run one full research cycle and return an LLM-summarized report."""
        logger.info("Starting research cycle...")

        # Pick random subset of topics
        topics = random.sample(RESEARCH_TOPICS, min(TOPICS_PER_CYCLE, len(RESEARCH_TOPICS)))

        # Gather search results and RSS in parallel
        search_tasks = [self._research_topic(t) for t in topics]
        rss_task = self._fetch_rss_feeds()

        all_results = await asyncio.gather(*search_tasks, rss_task, return_exceptions=True)

        # Flatten results
        raw_findings = []
        for i, result in enumerate(all_results[:-1]):
            if isinstance(result, list):
                topic = topics[i] if i < len(topics) else "unknown"
                for item in result:
                    raw_findings.append({
                        "topic": topic,
                        "title": item.get("title", ""),
                        "url": item.get("url", ""),
                        "snippet": item.get("content_snippet", item.get("summary", "")),
                    })

        # RSS findings
        rss_results = all_results[-1]
        if isinstance(rss_results, list):
            for item in rss_results:
                raw_findings.append({
                    "topic": "RSS Feed",
                    "title": item.get("title", ""),
                    "url": item.get("url", ""),
                    "snippet": item.get("summary", ""),
                })

        if not raw_findings:
            return "No new findings in this research cycle."

        # Build context for LLM
        findings_text = ""
        for i, f in enumerate(raw_findings[:20], 1):
            findings_text += f"\n--- Finding {i} ---\n"
            findings_text += f"Topic: {f['topic']}\n"
            findings_text += f"Title: {f['title']}\n"
            findings_text += f"URL: {f['url']}\n"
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
                    "4. Trending open-source AI projects\n\n"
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

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()
