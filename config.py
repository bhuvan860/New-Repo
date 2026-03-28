import os
from dotenv import load_dotenv

load_dotenv()

# OpenRouter
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

# Free models on OpenRouter (ordered by preference - agent rotates through these)
FREE_MODELS = [
    "google/gemma-3-4b-it:free",
    "google/gemma-3-1b-it:free",
    "meta-llama/llama-4-scout:free",
    "meta-llama/llama-4-maverick:free",
    "meta-llama/llama-3.3-8b-instruct:free",
    "mistralai/mistral-small-3.1-24b-instruct:free",
    "qwen/qwen3-4b:free",
    "qwen/qwen3-8b:free",
    "deepseek/deepseek-r1-0528:free",
    "microsoft/phi-4-reasoning-plus:free",
    "google/gemini-2.0-flash-exp:free",
    "google/gemini-2.5-pro-exp-03-25:free",
]

# Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_IDS = [
    cid.strip()
    for cid in os.getenv("TELEGRAM_CHAT_IDS", "").split(",")
    if cid.strip()
]

# Research settings
RESEARCH_INTERVAL_MINUTES = int(os.getenv("RESEARCH_INTERVAL_MINUTES", "60"))
TOPICS_PER_CYCLE = int(os.getenv("TOPICS_PER_CYCLE", "5"))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# Digest settings
DAILY_DIGEST_HOUR = int(os.getenv("DAILY_DIGEST_HOUR", "9"))  # Hour in UTC to send daily digest
WEEKLY_DIGEST_DAY = int(os.getenv("WEEKLY_DIGEST_DAY", "0"))  # 0=Monday, 6=Sunday

# Health monitoring
HEALTH_ALERT_HOURS = int(os.getenv("HEALTH_ALERT_HOURS", "3"))  # Alert if no scan in N hours

# Database
DB_PATH = os.path.join(os.path.dirname(__file__), "data", "agent.db")

# Research topics the agent continuously scans
RESEARCH_TOPICS = [
    "new AI web applications launched this week",
    "new AI mobile apps released recently",
    "AI automation tools and workflows 2024 2025 2026",
    "AI agents and agentic frameworks new releases",
    "AI coding assistants and developer tools updates",
    "AI image generation and video generation new tools",
    "AI chatbot platforms and conversational AI updates",
    "no-code AI app builders and platforms",
    "AI API services and new model releases",
    "AI productivity tools and workspace automation",
    "AI SaaS startups launched recently",
    "open source AI projects trending on GitHub",
]

# Categories for subscription filtering
CATEGORIES = {
    "apps": ["web app", "mobile app", "saas", "platform", "app builder"],
    "models": ["model release", "llm", "gpt", "claude", "gemini", "open source model", "fine-tune"],
    "coding": ["coding assistant", "developer tool", "ide", "copilot", "code generation"],
    "automation": ["automation", "workflow", "agent", "agentic", "no-code", "low-code"],
    "image_video": ["image generation", "video generation", "diffusion", "stable diffusion", "midjourney", "dall-e"],
    "open_source": ["open source", "github", "hugging face", "trending repo"],
}

# RSS feeds to monitor
RSS_FEEDS = [
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://news.ycombinator.com/rss",
    "https://www.producthunt.com/feed",
    "https://aitools.fyi/rss",
]

# GitHub trending URL for scraping
GITHUB_TRENDING_URL = "https://github.com/trending?since=daily"
GITHUB_TRENDING_ML_URL = "https://github.com/trending/python?since=daily"

# Search engines to rotate through
SEARCH_URLS = [
    "https://html.duckduckgo.com/html/?q={}",
    "https://search.brave.com/search?q={}",
]
