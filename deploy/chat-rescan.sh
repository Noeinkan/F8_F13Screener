#!/usr/bin/env bash
# /rescan from the Telegram chat: redo the analysis instead of repeating it.
#
# The SEC pass is not started here: telegram_commands.py wakes the f8-screener
# loop directly (the same event /start uses). This script starts F9's nightly
# job out of schedule: House/Senate/OGE ingest, CSV export, the Congress
# alerts, then the F2 alpha digest, which nightly_ingest.sh already chains.
# Everything it sends is new-only, exactly as at night.
#
# The ingest takes minutes, so it is handed to systemd as a transient unit and
# this script returns at once. Started as a plain child it would belong to
# f8-screener's cgroup and die with any restart of the poller. nightly_ingest.sh
# takes the same flock as the cron, so a rescan during the nightly run exits
# without doing anything twice.

set -u

F9_REPO="${F9_REPO:-/opt/F9_CongressTrading}"
UNIT="f9-chat-rescan-$(date +%Y%m%d-%H%M%S)"

if ! systemd-run --unit="$UNIT" --collect --quiet \
     bash "$F9_REPO/scripts/nightly_ingest.sh"; then
  echo "FAIL Congress ingest: systemd-run refused the job"
  exit 1
fi
echo "OK   13F screener: SEC check started"
echo "OK   Congress ingest started (unit ${UNIT}; log /var/log/f9-congress-trading/ingest.log)"
echo "     The alpha digest follows at the end of the ingest, if there is anything new."
