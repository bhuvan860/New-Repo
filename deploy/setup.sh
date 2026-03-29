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
NGINX_CONF="/etc/nginx/sites-available/ai-research-agent"
SSL_DIR="/etc/ssl/ai-research-agent"

echo "============================================"
echo "  AI Research Agent - VPS Setup"
echo "============================================"

# ── 1. Install system dependencies ──────────────────────────────
echo "[1/7] Installing system dependencies..."
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip git curl nginx openssl

# ── 2. Clone or update the repository ───────────────────────────
echo "[2/7] Setting up project directory..."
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
echo "[3/7] Setting up Python environment..."
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q

# ── 4. Create directories ──────────────────────────────────────
echo "[4/7] Creating data directories..."
mkdir -p data logs

# ── 5. Setup .env if not exists ─────────────────────────────────
echo "[5/7] Checking configuration..."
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
echo "[6/7] Installing systemd service..."
cp deploy/ai-research-agent.service /etc/systemd/system/${SERVICE_NAME}.service
systemctl daemon-reload
systemctl enable ${SERVICE_NAME}

# ── 7. Setup HTTPS reverse proxy (fixes secure context error) ──
echo "[7/7] Setting up HTTPS reverse proxy..."

# Generate self-signed SSL certificate if not present
if [ ! -f "$SSL_DIR/cert.pem" ]; then
    mkdir -p "$SSL_DIR"
    openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
        -keyout "$SSL_DIR/key.pem" \
        -out "$SSL_DIR/cert.pem" \
        -subj "/CN=$(hostname -I | awk '{print $1}')" \
        2>/dev/null
    echo "  Generated self-signed SSL certificate."
fi

# Create nginx HTTPS reverse proxy config
cat > "$NGINX_CONF" <<'NGINX'
server {
    listen 443 ssl;
    server_name _;

    ssl_certificate     /etc/ssl/ai-research-agent/cert.pem;
    ssl_certificate_key /etc/ssl/ai-research-agent/key.pem;

    # Proxy to OpenClaw dashboard (default port 9090)
    location / {
        proxy_pass http://127.0.0.1:9090;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
NGINX

# Enable the site
ln -sf "$NGINX_CONF" /etc/nginx/sites-enabled/ai-research-agent
# Remove default site if it conflicts on port 443
rm -f /etc/nginx/sites-enabled/default

# Test and reload nginx
nginx -t 2>/dev/null && systemctl reload nginx
systemctl enable nginx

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
echo "HTTPS proxy is configured on port 443."
echo "Access the dashboard at: https://$(hostname -I | awk '{print $1}')"
echo "  (Accept the self-signed certificate warning in your browser)"
echo ""
echo "Alternative: Use SSH tunnel to avoid certificate warnings:"
echo "  ssh -L 9090:localhost:9090 root@$(hostname -I | awk '{print $1}')"
echo "  Then open: http://localhost:9090"
echo ""
echo "The agent will auto-start on VPS reboot."
echo ""
