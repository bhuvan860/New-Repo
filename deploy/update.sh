#!/usr/bin/env bash
#
# AI Research Agent - Update Script
# Pull latest changes and restart the service
#
set -euo pipefail

INSTALL_DIR="/opt/ai-research-agent"
SERVICE_NAME="ai-research-agent"

echo "Updating AI Research Agent..."

cd "$INSTALL_DIR"

# Pull latest
git pull origin "$(git branch --show-current)"

# Update dependencies
source venv/bin/activate
pip install -r requirements.txt -q

# Restart service
systemctl restart ${SERVICE_NAME}

echo "Update complete! Checking status..."
sleep 2
systemctl status ${SERVICE_NAME} --no-pager -l
