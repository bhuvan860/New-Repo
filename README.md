# AI Research Agent

A self-hosted AI agent that continuously scans the web for new AI tools, apps, and automation news. Deployed on your VPS, it auto-starts on boot and sends research updates to your Telegram.

## Features

- **Continuous Web Research** — Scans search engines and RSS feeds for AI news, tools, and apps
- **GitHub Trending** — Monitors trending AI/ML repositories on GitHub daily
- **OpenRouter Free Models** — Uses free LLM models via OpenRouter; auto-switches when quota is exhausted
- **Telegram Integration** — Sends periodic updates and responds to your messages/commands
- **Bookmark System** — Save and manage interesting findings via Telegram
- **Smart Notifications** — Quiet mode, category subscriptions, filtered broadcasts
- **Trend Tracking** — Tracks most-mentioned tools/topics over time
- **Daily Digest** — Automated daily summary of all findings
- **Export Reports** — Download your research history as a file
- **Health Monitoring** — Self-monitoring with alerts and error logging
- **Duplicate Detection** — Tracks seen URLs to avoid reporting the same thing twice
- **Auto-Start on Boot** — Runs as a systemd service on your Hostinger VPS
- **SQLite Database** — Tracks research history, bookmarks, preferences, and trends

## Architecture

```
┌──────────────────────────────────────────────────────┐
│                     agent.py                         │
│               (Main Orchestrator)                    │
│     Research Loop │ Digest Loop │ Health Monitor     │
├──────────┬────────┴──┬──────────┴┬───────────────────┤
│ llm_     │ research  │ telegram_ │ database          │
│ client   │ er.py     │ bot.py    │ .py               │
│ .py      │           │           │                   │
├──────────┼───────────┼───────────┼───────────────────┤
│OpenRouter│Web Search │ Telegram  │ SQLite            │
│ API      │RSS Feeds  │ Bot API   │ (reports, URLs,   │
│          │GitHub     │           │  bookmarks, prefs,│
│          │Trending   │           │  trends, health)  │
└──────────┴───────────┴───────────┴───────────────────┘
```

## Quick Deploy on Hostinger VPS

### 1. SSH into your VPS

```bash
ssh root@your-vps-ip
```

### 2. Run the setup script

```bash
curl -sSL https://raw.githubusercontent.com/bhuvan860/new-repo/claude/ai-agent-vps-research-WhWRf/deploy/setup.sh | bash
```

Or clone manually:
```bash
git clone -b claude/ai-agent-vps-research-WhWRf https://github.com/bhuvan860/new-repo.git /opt/ai-research-agent
cd /opt/ai-research-agent
bash deploy/setup.sh
```

### 3. Configure your API keys

```bash
nano /opt/ai-research-agent/.env
```

Fill in:
- `OPENROUTER_API_KEY` — Get free key at [openrouter.ai](https://openrouter.ai)
- `TELEGRAM_BOT_TOKEN` — Create bot via [@BotFather](https://t.me/BotFather) on Telegram
- `TELEGRAM_CHAT_IDS` — Get your ID from [@userinfobot](https://t.me/userinfobot)

### 4. Start the agent

```bash
systemctl start ai-research-agent
```

### 5. Verify it's running

```bash
systemctl status ai-research-agent
journalctl -u ai-research-agent -f
```

## Telegram Commands

### Research
| Command | Description |
|---------|-------------|
| `/research <topic>` | Research a specific topic on demand |
| `/force_scan` | Trigger an immediate research cycle |
| `/digest` | Get a summary digest of recent findings |
| `/trends` | Show trending AI topics this week |
| `/trends <days>` | Show trends for a custom time range |
| *Any text message* | Agent will research whatever you send |

### Bookmarks
| Command | Description |
|---------|-------------|
| `/save <title> \| <url>` | Save a bookmark |
| `/saved` | View your saved bookmarks |
| `/unsave <id>` | Remove a bookmark by ID |

### Notifications
| Command | Description |
|---------|-------------|
| `/quiet` | Pause broadcast notifications |
| `/resume` | Resume broadcast notifications |
| `/subscribe <category>` | Subscribe to a category |
| `/unsubscribe <category>` | Unsubscribe from a category |
| `/categories` | List available categories and your subscriptions |

### System
| Command | Description |
|---------|-------------|
| `/start` | Initialize the bot |
| `/help` | Show all commands |
| `/status` | Agent uptime, model, scan count |
| `/model` | Show current LLM model |
| `/export` | Download recent reports as a file |
| `/export <count>` | Export a specific number of reports |
| `/logs` | View recent agent errors/warnings |

## Categories

Subscribe to specific categories to only receive updates you care about:

| Category | Topics |
|----------|--------|
| `apps` | Web apps, mobile apps, SaaS platforms |
| `models` | LLM releases, model updates, fine-tuning |
| `coding` | Coding assistants, developer tools, IDEs |
| `automation` | Workflows, agents, no-code/low-code |
| `image_video` | Image/video generation, diffusion models |
| `open_source` | GitHub trending, Hugging Face, open source AI |

Use `/subscribe all` to get everything, or pick specific categories.

## How Model Rotation Works

The agent maintains a list of free OpenRouter models. When a model returns HTTP 429 (rate limit) or 402/403 (quota exhausted), it automatically:

1. Marks the model as "on cooldown" for 1 hour
2. Switches to the next available free model
3. If ALL models are exhausted, resets cooldowns and retries from the top

Current free models in rotation:
- Google Gemma 3 (4B, 1B)
- Meta LLaMA 4 (Scout, Maverick)
- Mistral Small 3.1
- Qwen 3 (4B, 8B)
- DeepSeek R1
- Microsoft Phi-4
- Google Gemini 2.0/2.5

## Management

```bash
# Check status
systemctl status ai-research-agent

# View live logs
journalctl -u ai-research-agent -f

# Restart
systemctl restart ai-research-agent

# Stop
systemctl stop ai-research-agent

# Update to latest code
bash /opt/ai-research-agent/deploy/update.sh
```

## Configuration

All settings are in `.env`. See `.env.example` for all options:

- `RESEARCH_INTERVAL_MINUTES` — How often to scan (default: 60)
- `TOPICS_PER_CYCLE` — Topics to research per scan (default: 5)
- `LOG_LEVEL` — DEBUG, INFO, WARNING, ERROR
- `DAILY_DIGEST_HOUR` — Hour in UTC for daily digest (default: 9)
- `WEEKLY_DIGEST_DAY` — Day for weekly digest (default: 0 = Monday)
- `HEALTH_ALERT_HOURS` — Alert if no scan in N hours (default: 3)

## Project Structure

```
├── agent.py              # Main orchestrator (research + digest + health loops)
├── llm_client.py         # OpenRouter client with model rotation
├── researcher.py         # Web scraping, RSS, GitHub trending, digest generation
├── telegram_bot.py       # Telegram bot with 15+ commands
├── database.py           # SQLite (reports, URLs, bookmarks, prefs, trends, health)
├── config.py             # Configuration, categories, and constants
├── requirements.txt      # Python dependencies
├── .env.example          # Environment template
└── deploy/
    ├── ai-research-agent.service  # systemd unit file
    ├── setup.sh                   # VPS setup script
    └── update.sh                  # Update script
```
