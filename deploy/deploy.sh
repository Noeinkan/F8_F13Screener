#!/usr/bin/env bash
# Continuous deployment: push the current commit, then update the VPS from Git.
# Usage (from Git Bash / WSL / Mac terminal):
#   bash deploy/deploy.sh
#   bash deploy/deploy.sh --skip-push   # deploy current commit if it is already on origin/main
#   bash deploy/deploy.sh --skip-tests  # skip local test gate
#   bash deploy/deploy.sh --tests "tests/test_storage.py -q"
#   bash deploy/deploy.sh --rebuild-db  # rebuild DuckDB used by dashboard
#   bash deploy/deploy.sh --rebuild-db --workers 2
#   bash deploy/deploy.sh --full        # no shortcuts: all tests, npm ci, frontend build
#
# Steps whose inputs did not change are skipped:
#   - tests: when only frontend/, docs/ or root *.md changed since the last commit
#     that passed them on this PC (the committed-secrets check always runs);
#   - npm ci: when package.json and package-lock.json match the installed modules;
#   - frontend build: when frontend/ matches the last successful build.
set -euo pipefail

VPS="root@77.42.70.26"
APP_DIR="/opt/F8_F13Screener"
DEPLOY_BRANCH="main"
SKIP_PUSH=false
SKIP_TESTS=false
TEST_ARGS="tests/"
REBUILD_DB=false
WORKERS=1
FULL=false
# Parallel pytest processes. Measured on a 16-thread PC: 1 -> 106 s, 4 -> 75 s,
# 6 -> 51 s, 8 -> 65 s, 16 -> 127 s (they compete for the disk).
TEST_PROCESSES=6

while [ $# -gt 0 ]; do
    case "$1" in
        --skip-push)
            SKIP_PUSH=true
            shift
            ;;
        --skip-tests)
            SKIP_TESTS=true
            shift
            ;;
        --tests)
            if [ $# -lt 2 ]; then
                echo "Errore: --tests richiede una stringa argomenti pytest"
                exit 1
            fi
            TEST_ARGS="$2"
            shift 2
            ;;
        --rebuild-db)
            REBUILD_DB=true
            shift
            ;;
        --workers)
            if [ $# -lt 2 ]; then
                echo "Errore: --workers richiede un valore numerico"
                exit 1
            fi
            WORKERS="$2"
            shift 2
            ;;
        --full)
            FULL=true
            shift
            ;;
        *)
            echo "Argomento non riconosciuto: $1"
            echo "Uso: bash deploy/deploy.sh [--skip-push] [--skip-tests] [--tests \"...\"] [--rebuild-db] [--workers N] [--full]"
            exit 1
            ;;
    esac
done

CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
LOCAL_COMMIT="$(git rev-parse HEAD)"
REPO_URL="$(git remote get-url origin)"
DEPLOY_REPO_URL="${DEPLOY_REPO_URL:-}"
DEPLOY_GITHUB_TOKEN="${DEPLOY_GITHUB_TOKEN:-${GITHUB_TOKEN:-}}"
GITHUB_REPO_PATH=""

if [ -z "$DEPLOY_GITHUB_TOKEN" ] && [ "${DEPLOY_PROMPT_GITHUB_TOKEN:-0}" = "1" ] && [ -t 0 ]; then
    read -r -s -p "GitHub token (input hidden): " DEPLOY_GITHUB_TOKEN
    echo
fi

if [[ "$REPO_URL" =~ ^https://github\.com/(.+)$ ]]; then
    GITHUB_REPO_PATH="${BASH_REMATCH[1]}"
elif [[ "$REPO_URL" =~ ^git@github\.com:(.+)$ ]]; then
    GITHUB_REPO_PATH="${BASH_REMATCH[1]}"
fi

if [ -z "$DEPLOY_REPO_URL" ]; then
    if [ -n "$DEPLOY_GITHUB_TOKEN" ] && [ -n "$GITHUB_REPO_PATH" ]; then
        DEPLOY_REPO_URL="https://x-access-token:${DEPLOY_GITHUB_TOKEN}@github.com/${GITHUB_REPO_PATH}"
    elif [ -n "$GITHUB_REPO_PATH" ]; then
        DEPLOY_REPO_URL="git@github.com:${GITHUB_REPO_PATH}"
    else
        DEPLOY_REPO_URL="$REPO_URL"
    fi
fi

if [ "$CURRENT_BRANCH" != "$DEPLOY_BRANCH" ]; then
    echo "Errore: deploy consentito solo da '$DEPLOY_BRANCH' (branch corrente: '$CURRENT_BRANCH')"
    exit 1
fi

if [ -n "$(git status --porcelain)" ]; then
    echo "Errore: working tree non pulito. Commit/stash le modifiche prima del deploy."
    git status --short
    exit 1
fi

# The units bind the dashboard to the server itself; the only way in is the
# password-protected vhost from deploy/edge-install.sh. Deploying before that
# vhost exists would leave the dashboard unreachable, so refuse. 401 is the
# healthy answer: nginx is there and asking for the login.
# Pinned to the VPS address: the question is whether the vhost exists there,
# and a local resolver still caching "no such name" must not answer it.
EDGE_URL="https://13f.noeinsolutions.com/"
EDGE_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 \
    --resolve "13f.noeinsolutions.com:443:${VPS#*@}" "$EDGE_URL" || true)"
if [ "$EDGE_CODE" != "401" ]; then
    echo "Errore: $EDGE_URL risponde '$EDGE_CODE' invece di 401."
    echo "        Il vhost del dashboard non e' installato: esegui prima 'bash deploy/edge-install.sh --set-password'."
    exit 1
fi

if [ "$SKIP_TESTS" = false ]; then
    echo "→ Running local tests before deploy..."

    if [ -x ".venv/Scripts/python.exe" ]; then
        TEST_PYTHON=".venv/Scripts/python.exe"
    elif [ -x "venv/Scripts/python.exe" ]; then
        TEST_PYTHON="venv/Scripts/python.exe"
    elif [ -x ".venv/bin/python" ]; then
        TEST_PYTHON=".venv/bin/python"
    elif [ -x "venv/bin/python" ]; then
        TEST_PYTHON="venv/bin/python"
    elif command -v python3 >/dev/null 2>&1; then
        TEST_PYTHON="python3"
    elif command -v python >/dev/null 2>&1; then
        TEST_PYTHON="python"
    else
        echo "Errore: nessun interprete Python trovato per eseguire pytest"
        exit 1
    fi

    # Last commit that passed the whole suite on this PC. The tree is clean here,
    # so the commit describes exactly what was tested.
    PASSED_FILE="$(git rev-parse --git-dir)/deploy-tests-passed"
    PASSED_COMMIT="$(cat "$PASSED_FILE" 2>/dev/null || true)"
    TESTS_NEEDED=true
    if [ "$FULL" = false ] && [ "$TEST_ARGS" = "tests/" ] && [ -n "$PASSED_COMMIT" ] \
        && CHANGED="$(git diff --name-only --no-renames "$PASSED_COMMIT" HEAD 2>/dev/null)"; then
        if ! grep -qvE '^(frontend/.*|docs/.*|[^/]+\.md)?$' <<<"$CHANGED"; then
            TESTS_NEEDED=false
        fi
    fi

    if [ "$TESTS_NEEDED" = true ]; then
        PARALLEL=""
        if [ "$TEST_ARGS" != "tests/" ]; then
            :  # a hand-picked subset is too small to pay for extra processes
        elif "$TEST_PYTHON" -c "import xdist" >/dev/null 2>&1; then
            PARALLEL="-n $TEST_PROCESSES --dist worksteal"
        else
            echo "  (pytest-xdist non installato: test in serie, piu' lenti)"
        fi
        # shellcheck disable=SC2086
        "$TEST_PYTHON" -m pytest $PARALLEL $TEST_ARGS
        if [ "$TEST_ARGS" = "tests/" ]; then
            echo "$LOCAL_COMMIT" > "$PASSED_FILE"
        fi
    else
        echo "→ Nothing the suite covers changed since ${PASSED_COMMIT:0:12}: secrets check only (--full runs everything)"
        "$TEST_PYTHON" -m pytest -q tests/test_no_committed_secrets.py
    fi
    echo "✓ Test gate passed"
fi

if [ "$SKIP_PUSH" = false ]; then
    echo "→ Pushing $DEPLOY_BRANCH to GitHub..."
    git push origin "$DEPLOY_BRANCH"
fi

echo "→ Deploying commit ${LOCAL_COMMIT:0:12} to VPS ($VPS)..."
if [ -n "$GITHUB_REPO_PATH" ]; then
    if [ -n "$DEPLOY_GITHUB_TOKEN" ]; then
        echo "→ VPS repository auth: HTTPS token (repo: $GITHUB_REPO_PATH)"
    else
        echo "→ VPS repository auth: SSH key (repo: $GITHUB_REPO_PATH)"
    fi
else
    echo "→ VPS repository URL configured from origin"
fi
ssh "$VPS" bash -s -- "$APP_DIR" "$DEPLOY_REPO_URL" "$DEPLOY_BRANCH" "$LOCAL_COMMIT" "$REBUILD_DB" "$WORKERS" "$FULL" <<'REMOTE'
set -euo pipefail
APP_DIR="$1"
REPO_URL="$2"
DEPLOY_BRANCH="$3"
LOCAL_COMMIT="$4"
REBUILD_DB="$5"
WORKERS="$6"
FULL="$7"

if [ ! -d "$APP_DIR/.git" ]; then
    BACKUP_DIR=""
    if [ -e "$APP_DIR" ]; then
        BACKUP_DIR="${APP_DIR}.pre-git.$(date +%Y%m%d%H%M%S)"
        echo "→ Existing non-Git app directory found; moving it to $BACKUP_DIR"
        mv "$APP_DIR" "$BACKUP_DIR"
    fi

    git clone "$REPO_URL" "$APP_DIR"

    if [ -n "$BACKUP_DIR" ]; then
        for item in config_secret.py config data cache logs src/core/data src/core/logs; do
            if [ -e "$BACKUP_DIR/$item" ]; then
                mkdir -p "$APP_DIR/$(dirname "$item")"
                rm -rf "$APP_DIR/$item"
                cp -a "$BACKUP_DIR/$item" "$APP_DIR/$item"
            fi
        done
    fi
fi
cd "$APP_DIR"
git remote set-url origin "$REPO_URL"
git fetch --prune origin "$DEPLOY_BRANCH"
git cat-file -e "$LOCAL_COMMIT^{commit}"
# config_secret.py used to be tracked. The commit that untracks it turns the
# reset below into a delete of the server's only copy of the credentials, and
# the poller then fails to start. Carry it across the reset; once the server is
# past that commit the file is merely gitignored and the save/restore no-ops.
SECRET_BACKUP=""
if [ -f "$APP_DIR/config_secret.py" ]; then
    SECRET_BACKUP="$(mktemp)"
    cp -a "$APP_DIR/config_secret.py" "$SECRET_BACKUP"
fi
git reset --hard "$LOCAL_COMMIT"
if [ -n "$SECRET_BACKUP" ]; then
    [ -f "$APP_DIR/config_secret.py" ] || cp -a "$SECRET_BACKUP" "$APP_DIR/config_secret.py"
    rm -f "$SECRET_BACKUP"
fi
SERVER_COMMIT="$(git rev-parse HEAD)"
if [ "$SERVER_COMMIT" != "$LOCAL_COMMIT" ]; then
    echo "Errore: commit server $SERVER_COMMIT diverso da commit deploy $LOCAL_COMMIT"
    exit 1
fi
echo "→ VPS source now at $(git rev-parse --short HEAD)"
if [ ! -x "$APP_DIR/venv/bin/python" ]; then
    python3 -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
"$APP_DIR/venv/bin/pip" install --quiet -r requirements.txt
if [ "$REBUILD_DB" = true ]; then
    echo "→ Rebuild storico + DB dashboard (workers=$WORKERS)..."
    "${APP_DIR}/venv/bin/python" -m src.cli.process_historical_13f full --yes --full-refresh --save-db --workers "$WORKERS"
    echo "→ Export CSV dashboard in data/exports..."
    "${APP_DIR}/venv/bin/python" -m src.cli.process_historical_13f export --export-scope both --output-dir data/exports
fi
# Each stamp is written only after its step succeeds, and lives in the folder the
# step wipes when it runs (npm ci: node_modules, vite: dist). So a failed step, or
# a build started by hand, removes it and is never mistaken for a good one.
MODULES_STAMP="$APP_DIR/frontend/node_modules/.deploy-stamp"
BUILD_STAMP="$APP_DIR/frontend/dist/.deploy-stamp"
MODULES_ID="$(node -v) $(git rev-parse HEAD:frontend/package.json HEAD:frontend/package-lock.json | tr '\n' ' ')"
BUILD_ID="$(node -v) $(git rev-parse HEAD:frontend)"
# Files edited or added by hand on the server are not in BUILD_ID: rebuild then.
if [ "$FULL" = false ] && [ -f frontend/dist/index.html ] \
    && [ -z "$(git status --porcelain -- frontend)" ] \
    && [ "$(cat "$BUILD_STAMP" 2>/dev/null || true)" = "$BUILD_ID" ]; then
    echo "→ Frontend unchanged: keeping the current build"
else
    if [ "$FULL" = false ] && [ "$(cat "$MODULES_STAMP" 2>/dev/null || true)" = "$MODULES_ID" ]; then
        echo "→ Frontend libraries unchanged: skipping npm ci"
    else
        (cd frontend && npm ci --no-audit --no-fund)
        echo "$MODULES_ID" > "$MODULES_STAMP"
    fi
    echo "→ Building the production dashboard..."
    (cd frontend && npm run build)
    echo "$BUILD_ID" > "$BUILD_STAMP"
fi

sed -i 's/\r$//' deploy/f8-screener.service deploy/f8-api.service deploy/f8-web.service deploy/f8-web.socket deploy/f8-heartbeat.service deploy/f8-heartbeat.timer deploy/f8-poll.env
# Migrate the old standalone Vite service before the socket takes its port.
if [ "$(systemctl is-enabled f8-web.socket 2>/dev/null || true)" = "not-found" ]; then
    systemctl stop f8-web.service 2>/dev/null || true
fi
if [ "$(systemctl is-enabled f8-web.service 2>/dev/null || true)" = "enabled" ]; then
    systemctl disable --now f8-web.service
fi
cp deploy/f8-screener.service /etc/systemd/system/
cp deploy/f8-api.service /etc/systemd/system/
cp deploy/f8-web.service /etc/systemd/system/
cp deploy/f8-web.socket /etc/systemd/system/
cp deploy/f8-heartbeat.service /etc/systemd/system/
cp deploy/f8-heartbeat.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable f8-screener f8-api >/dev/null 2>&1 || true
systemctl restart f8-screener
systemctl restart f8-api
systemctl enable --now f8-web.socket
echo "→ Checking the built dashboard and API on the bridge..."
curl --fail --silent --show-error --retry 8 --retry-all-errors --retry-delay 1 --max-time 5 \
    "http://172.17.0.1:5173/holdings-search?q=AAPL&from=sfa" | grep -F 'src="/assets/'
curl --fail --silent --show-error --max-time 5 http://172.17.0.1:5173/api/health
echo
# The reporter is a timer, not a long-running service: enable --now starts the
# timer (which then triggers the oneshot), rather than running the pass here.
systemctl enable --now f8-heartbeat.timer >/dev/null 2>&1 || true
# Remove the legacy Streamlit dashboard if it is still installed on a host
# that pre-dates the React+FastAPI migration.
if [ -f /etc/systemd/system/f8-dashboard.service ]; then
    echo "→ Disabling legacy Streamlit dashboard service (f8-dashboard)..."
    systemctl disable --now f8-dashboard >/dev/null 2>&1 || true
    rm -f /etc/systemd/system/f8-dashboard.service
    systemctl daemon-reload
fi
echo "✓ VPS aggiornato"
REMOTE

echo "✓ Deploy completato"
echo "   Commit: $LOCAL_COMMIT"
echo "   Poll schedule: 09:00, 12:00, 18:00 America/New_York (deploy/f8-poll.env)"
echo "   Host timezone is not the poll clock: ssh $VPS timedatectl"
echo "   Log live: ssh $VPS 'journalctl -u f8-screener -f'"
echo "   API log: ssh $VPS 'journalctl -u f8-api -f'"
echo "   Web log: ssh $VPS 'journalctl -u f8-web -u f8-web.socket -f'"
echo "   Reporter log: ssh $VPS 'journalctl -u f8-heartbeat -f'"
echo "   Dashboard URL: https://13f.noeinsolutions.com  (login richiesto)"
if [ "$REBUILD_DB" = true ]; then
    echo "   DB rebuilt: $APP_DIR/src/core/data/13f_dashboard.duckdb"
fi
