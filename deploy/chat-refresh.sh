#!/usr/bin/env bash
# /refresh from the Telegram chat: send the latest state of all three products
# to the Alpha Alerts channel again, even if it was already sent.
#
# Run by f8-screener.service (root) from src/core/telegram_commands.py, the
# only process that reads the shared bot's messages. Each step is independent:
# one that fails is reported and the others still run. The last lines of this
# output go back to whoever typed the command.
#
#   1. F8  the "Screener attivo" status line (notify_reporter --heartbeat-now)
#   2. F9  the Congress roundup (notify-digest --force, as the deploy user that
#          owns F9's data, same as the nightly job)
#   3. F2  the alpha digest over the whole window (lib.alpha_flow --resend);
#          nothing is marked as seen, so tomorrow's digest is unchanged
#
# Paths are overridable for a host laid out differently.

set -u

F8_REPO="${F8_REPO:-/opt/F8_F13Screener}"
F9_REPO="${F9_REPO:-/opt/F9_CongressTrading}"
F9_USER="${F9_USER:-deploy}"
ALPHA_LAB_CONTAINER="${ALPHA_LAB_CONTAINER:-site-alpha-lab-web}"

rc=0

step() {
  local label="$1"; shift
  local out
  if out="$("$@" 2>&1)"; then
    echo "OK   ${label}"
  else
    rc=1
    echo "FAIL ${label}: $(printf '%s' "$out" | tail -n 3)"
  fi
}

step "13F screener" \
  env -C "$F8_REPO" PYTHONPATH="$F8_REPO" "$F8_REPO/venv/bin/python" -m src.cli.notify_reporter --heartbeat-now

step "Congress digest" \
  runuser -u "$F9_USER" -- env -C "$F9_REPO" "$F9_REPO/.venv/bin/python" -m src.main notify-digest --force

step "alpha digest" \
  docker exec "$ALPHA_LAB_CONTAINER" python -m lib.alpha_flow --resend

exit "$rc"
