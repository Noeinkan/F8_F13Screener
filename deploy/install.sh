#!/usr/bin/env bash
# One-time setup on the VPS. Run as ubuntu@77.42.70.26.
# Usage: bash deploy/install.sh
set -euo pipefail

APP_DIR="/opt/F8_F13Screener"
REPO_URL="https://github.com/Noeinkan/F8_F13Screener.git"   # update if different
APP_OWNER="$(id -un)"

echo "=== F8 F13 Screener — VPS install ==="

# 1. System packages
sudo apt-get update -qq
sudo apt-get install -y python3 python3-pip python3-venv git nodejs npm

# 2. Clone repo (or pull if already present)
if [ -d "$APP_DIR/.git" ]; then
    echo "→ Repo già presente, aggiorno..."
    cd "$APP_DIR" && git pull
else
    echo "→ Clono il repo in $APP_DIR..."
    sudo git clone "$REPO_URL" "$APP_DIR"
    sudo chown -R "$APP_OWNER:$APP_OWNER" "$APP_DIR"
fi

cd "$APP_DIR"

# 3. Python dependencies
if [ ! -x "$APP_DIR/venv/bin/python" ]; then
    python3 -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet -r requirements.txt

# 3b. Build the production dashboard
(cd "$APP_DIR/frontend" && npm ci --no-audit --no-fund && npm run build)

# 4. Config secret (must be created manually)
if [ ! -f "$APP_DIR/config_secret.py" ]; then
    echo ""
    echo "⚠️  ATTENZIONE: crea $APP_DIR/config_secret.py"
    echo "   Usa config_secret.template.py come riferimento."
    echo ""
fi

# 5. Data directories (paths.py creates them on import, but let's be safe)
"$APP_DIR/venv/bin/python" -c "import sys; sys.path.insert(0, '$APP_DIR'); from src.core import paths" || true

# 6. Install systemd services
echo "→ Installo i servizi systemd..."
sudo sed -i 's/\r$//' "$APP_DIR/deploy/f8-screener.service" "$APP_DIR/deploy/f8-api.service" "$APP_DIR/deploy/f8-web.service" "$APP_DIR/deploy/f8-web.socket" "$APP_DIR/deploy/f8-heartbeat.service" "$APP_DIR/deploy/f8-heartbeat.timer" "$APP_DIR/deploy/f8-poll.env"
if [ "$(systemctl is-enabled f8-web.socket 2>/dev/null || true)" = "not-found" ]; then
    sudo systemctl stop f8-web.service 2>/dev/null || true
fi
if [ "$(systemctl is-enabled f8-web.service 2>/dev/null || true)" = "enabled" ]; then
    sudo systemctl disable --now f8-web.service
fi
sudo cp "$APP_DIR/deploy/f8-screener.service"   /etc/systemd/system/
sudo cp "$APP_DIR/deploy/f8-api.service"       /etc/systemd/system/
sudo cp "$APP_DIR/deploy/f8-web.service"       /etc/systemd/system/
sudo cp "$APP_DIR/deploy/f8-web.socket"        /etc/systemd/system/
sudo cp "$APP_DIR/deploy/f8-heartbeat.service" /etc/systemd/system/
sudo cp "$APP_DIR/deploy/f8-heartbeat.timer"   /etc/systemd/system/
# Remove the legacy Streamlit dashboard service if present on this host
if [ -f /etc/systemd/system/f8-dashboard.service ]; then
    echo "→ Rimuovo servizio legacy f8-dashboard (Streamlit)..."
    sudo systemctl disable --now f8-dashboard >/dev/null 2>&1 || true
    sudo rm -f /etc/systemd/system/f8-dashboard.service
fi
sudo systemctl daemon-reload
sudo systemctl enable f8-screener f8-api f8-web.socket
sudo systemctl enable --now f8-heartbeat.timer

echo ""
echo "✓ Installazione completata."
echo ""
echo "Prossimi passi:"
echo "  1. Crea/verifica $APP_DIR/config_secret.py"
echo "  2. sudo systemctl start f8-screener"
echo "  3. sudo systemctl start f8-api"
echo "  4. sudo systemctl start f8-web.socket"
echo "  5. dashboard: https://13f.noeinsolutions.com (deploy/edge-install.sh)"
echo "  6. journalctl -u f8-screener -f        # per i log live"
echo ""
echo "Poll SEC: 09:00, 12:00 e 18:00 America/New_York (deploy/f8-poll.env)."
echo "Il fuso del server non sposta questi orari. Controlla con: timedatectl"
echo "  7. journalctl -u f8-api -f             # log API"
echo "  8. journalctl -u f8-web -u f8-web.socket -f  # log bridge proxy"
