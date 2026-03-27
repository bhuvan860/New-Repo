#!/usr/bin/env bash
#
# AI Research Agent - VPS Setup Script
# Run this on your Hostinger VPS as root
#
set -euo pipefail

INSTALL_DIR="/opt/ai-research-agent"
REPO_URL="https://github.com/bhuvan860/new-repo.git"
BRANCH="claude/ai-agent-vps-research-WhWRf"
SERVICE_NAME="ai-research-agent"

echo "============================================"
echo "  AI Research Agent - VPS Setup"
echo "============================================"

# ── 1. Install system dependencies ──────────────────────────────
echo "[1/6] Installing system dependencies..."
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git curl

# ── 2. Clone or update the repository ───────────────────────────
echo "[2/6] Setting up project directory..."
if [ -d "$INSTALL_DIR/.git" ]; then
    echo "  Updating existing installation..."
    cd "$INSTALL_DIR"
    git fetch origin "$BRANCH"
    git checkout "$BRANCH"
    git pull origin "$BRANCH"
else
    echo "  Fresh installation..."
    rm -rf "$INSTALL_DIR"
    git clone -b "$BRANCH" "$REPO_URL" "$INSTALL_DIR"
    cd "$INSTALL_DIR"
fi

# ── 3. Create virtual environment and install deps ──────────────
echo "[3/6] Setting up Python environment..."
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q

# ── 4. Create directories ──────────────────────────────────────
echo "[4/6] Creating data directories..."
mkdir -p data logs

# ── 5. Setup .env if not exists ─────────────────────────────────
echo "[5/6] Checking configuration..."
if [ ! -f .env ]; then
    cp .env.example .env
    echo ""
    echo "  ⚠️  IMPORTANT: Edit /opt/ai-research-agent/.env with your actual keys!"
    echo "  Required:"
    echo "    - OPENROUTER_API_KEY  (get from https://openrouter.ai)"
    echo "    - TELEGRAM_BOT_TOKEN (get from @BotFather on Telegram)"
    echo "    - TELEGRAM_CHAT_IDS  (get from @userinfobot on Telegram)"
    echo ""
else
    echo "  .env already exists, keeping current config."
fi

# ── 6. Install and enable systemd service ──────────────────────
echo "[6/6] Installing systemd service..."
cp deploy/ai-research-agent.service /etc/systemd/system/${SERVICE_NAME}.service
systemctl daemon-reload
systemctl enable ${SERVICE_NAME}

echo ""
echo "============================================"
echo "  Setup Complete!"
echo "============================================"
echo ""
echo "Next steps:"
echo "  1. Edit your config:  nano /opt/ai-research-agent/.env"
echo "  2. Start the agent:   systemctl start ${SERVICE_NAME}"
echo "  3. Check status:      systemctl status ${SERVICE_NAME}"
echo "  4. View logs:         journalctl -u ${SERVICE_NAME} -f"
echo ""
echo "The agent will auto-start on VPS reboot."
echo ""
