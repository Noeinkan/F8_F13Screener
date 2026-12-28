# AGENTS.md

> **Finance workspace.** For planning, prioritisation and decision analysis, read
> the shared [mission](../F0_FinancialFreedom/MISSION.md) and [working rules](../F0_FinancialFreedom/AGENTS.md) when available.
> Weigh financial, geographic, professional and time freedom alongside quality of life today.
> Challenge assumptions and flag poor uses of time or capital. Keep personal details out of Git.

Compact working notes for this repo.

See [PROJECT_INDEX.md](PROJECT_INDEX.md) first for the shortest route to the current repo map.

## Project

SEC 13F screener: poll SEC EDGAR RSS, filter tracked hedge funds by CIK, parse Information Table XML/HTML, store parsed holdings in canonical DuckDB (with SQLite runtime compatibility state), send Telegram alerts, and compare quarter-over-quarter portfolios.

## Commands

```powershell
# Install deps
rtk pip install -r requirements.txt

# Scheduled SEC poller (09:00, 12:00, 18:00 America/New_York)
rtk python -m src.main alerts

# Dashboard (canonical — React + FastAPI)
rtk python -m src.main dashboard
powershell -ExecutionPolicy Bypass -File .\dev.ps1

# Dashboard status — what is currently serving?
rtk python -m src.main status

# Legacy Streamlit dashboard (opt-in only)
rtk python -m src.main dashboard-streamlit
rtk python -m src.main dashboard-streamlit -Port 8503
rtk python -m src.main dashboard-streamlit -RebuildDb

# Historical refresh + dashboard DB
rtk python -m src.cli.process_historical_13f full --yes

# Optional CSV export from canonical DuckDB
rtk python -m src.cli.process_historical_13f export --export-scope both

# Tests
rtk pytest tests/ -v

# Single test file
rtk pytest tests/test_sec_client.py -v

# Cached filings viewer
rtk python -m src.cli.view_cached_filings

# Historical GUI
python src/gui/filing_processor_gui.py

# Local dashboard restart (thin wrapper: pre-flight port cleanup + dev.ps1)
.\dashboard.bat
.\dashboard.bat -Streamlit           # opt into legacy Streamlit
```

## Dashboard

The canonical dashboard is **React + FastAPI**, launched with **one** command:

- Windows: `.\dev.ps1` (or `rtk python -m src.main dashboard`)
- Anywhere: `rtk python -m src.main dashboard`

This always:
- pre-frees ports 5173-5179, 9001, 9002, 8501, 8502, 3000 via `scripts/_free_ports.ps1`
  so a stale listener never wins the race (use `-SkipFreePorts` to opt out).
- starts FastAPI on `http://127.0.0.1:9001` by default (`python -m src.api`); on the
  Hetzner VPS the API is pinned to **port 9002** via `API_SERVER_PORT` because another
  FastAPI app on that host already owns 9001. Locally, Vite's `/api` proxy target
  is `F8_API_PROXY_TARGET`; production has no Vite (see below).
- starts the Vite dev server on `http://127.0.0.1:5173` (proxies `/api` to the API)

If the UI looks stale, **first run** `rtk python -m src.main status`. It shows
which of the known ports (5173, 9001, 8501, 8502, 3000) are currently LISTENing,
the owning PID, and the command line, plus a one-line summary like
`Dashboard (React+FastAPI): running on http://127.0.0.1:5173 — api pid X, web pid Y`
or `stopped` / `partial`.

`dashboard.bat` is now a thin wrapper that runs `_free_ports.ps1` and then
delegates to `dev.ps1`. The legacy `start:no-browser` / `node server.js` paths
have been removed from `package.json` — there is no other way to bring the
dashboard up besides `dev.ps1` or `python -m src.main dashboard`. `npm start`
still works (it runs the same `concurrently` recipe) but `dev.ps1` is the
recommended entrypoint on Windows because of the pre-flight cleanup.

### Hetzner VPS deployment

On `77.42.70.26` production serves the **built** React bundle, not the Vite dev
server. `f8-api` (FastAPI on `127.0.0.1:9002`, `F8_STATIC_DIR=frontend/dist`)
answers both the pages and `/api`. `f8-web.socket` listens on the Docker bridge
`172.17.0.1:5173` and starts `f8-web.service`, which is only a
`systemd-socket-proxyd` forwarding to the API. Neither answers from the
internet. `deploy.sh` skips what did not change: the test suite (only the
committed-secrets check runs when nothing but `frontend/`, `docs/` or root `*.md`
changed since the last pass), `npm ci` (same lockfile) and the frontend build
(same `frontend/`); `--full` forces all three. It also disables
the old standalone Vite `f8-web.service`, and fails if the bridge does not
return the built page and `/api/health`. The only way in is the shared nginx edge:

- Dashboard: `https://13f.noeinsolutions.com/` — password protected (login `andrea.aita@noeinsolutions.com`)

The vhost and its password live in `deploy/edge/` and are installed with
`bash deploy/edge-install.sh` (`--set-password` to change the login). Run it
before `deploy.sh` on a host that lacks it; `deploy.sh` refuses to deploy while
that URL does not answer 401. The legacy Streamlit service
(`f8-dashboard.service`, port 8502) has been **removed from the repo and
disabled on the host**. Not to be confused with the public demo on
`13f.demos.noeinsolutions.com` (see below).

An app-level owner login also exists (`src/api/owner_login.py`, the same
`SITE_LOGIN_EMAIL` / `SITE_LOGIN_PASSWORD_HASH` as SearchForAlpha and Congress
Trading, plus `SITE_SECRET_KEY`). It is off unless `F8_LOGIN_REQUIRED=1`; with
the flag on and a variable missing, the API refuses to start. It cannot be
combined with `DEMO_MODE`. The header's **Apps** menu (`SiblingApps.tsx`,
`config/siblingApps.ts`) links to the sibling apps on the current ticker; it is
owner-only and never points at a demo. Contract shared by the three repos:
[docs/cross-app-links.md](docs/cross-app-links.md).

The Noein Agents bot reads `GET /api/service/holdings/search`, the only address
outside the nginx password. `src/api/service_token.py` demands
`Authorization: Bearer <F8_SERVICE_TOKEN>` there and refuses everyone while the
variable is unset. The token (32+ characters) lives on the server in
`/etc/f8-screener/api.env`, never in the repo. Changing the address means
changing `deploy/edge/f8-live.conf` too, then `bash deploy/edge-install.sh`.

`deploy/deploy.sh` and `deploy/install.sh` install Node.js, build the frontend,
register `f8-api.service`, `f8-web.socket` and `f8-web.service`, and remove the
legacy `f8-dashboard.service` if it still exists on the host.

If the DuckDB is stale or missing, rebuild with `rtk python -m src.cli.process_historical_13f full --yes`.
Dashboard analytics read from `src/core/data/13f_dashboard.duckdb` (DuckDB).
API layer lives in `src/api/`; React UI in `frontend/`.

## Poll schedule

`f8-screener` does not loop every 120 seconds. It stays running and queries SEC
at **09:00, 12:00 and 18:00 America/New_York**, including across EST/EDT.
`deploy/f8-poll.env` is the switch (`F13F_POLL_TIMES`, `F13F_POLL_TIMEZONE`)
and is loaded by both `f8-screener` and `f8-heartbeat`. The host timezone
(`timedatectl`, often UTC on a stock Hetzner image) does not move those
clocks; do not rewrite 09:00/12:00/18:00 to compensate. Behaviour differences
and the server commands: [docs/POLL_SCHEDULE.md](docs/POLL_SCHEDULE.md).

## Notifications

Telegram is the only channel. Two processes send:

- **`f8-screener`** sends a *single* filing alert — a headline (fund, quarter,
  date, `+3 nuove · −2 chiuse · ~5 variate`, the one biggest move in dollars,
  a ✏️ flag on 13F-HR/A amendments) with two buttons: **Confronto** (the
  dashboard's Compare tab pinned to this filing vs the previous one) and
  **EDGAR**. The per-position detail deliberately stays in the dashboard.
- **`f8-heartbeat`** (systemd timer, every 10 min) sends everything periodic:
  the wave digest (with "X di N fondi" progress in its header), the daily
  heartbeat (off on the server: `F13F_ENABLE_HEARTBEAT=false` in `f8-poll.env`;
  `/refresh` still sends it) and wave progress (both *silent*: no phone buzz), the dead-poller
  alarm and the pre-deadline reminder. Wave progress only goes out when the
  count moved and no digest already reported it.
- Both services need `F13F_DASHBOARD_BASE_URL`, or links fall back to
  `127.0.0.1`. If Telegram refuses a button URL, the notifier resends the same
  links as inline text instead of dropping the message.

- **Chat commands** (`src/core/telegram_commands.py`): `/start`, `/stop`,
  `/status`, `/refresh`, `/rescan`, `/help`, from authorized chats only.
  `f8-screener` is the **only** process allowed to read the shared bot's
  messages: Telegram gives each update to one reader and answers a second one
  with HTTP 409. F9 and the SearchForAlpha digest only send. `/refresh` and
  `/rescan` reach them through `deploy/chat-refresh.sh` and
  `deploy/chat-rescan.sh`, which hold the server paths.

The reporter runs out of process on purpose: a poller cannot report its own
death. If `f8-screener` crashes or hangs, the timer still fires. The poller
rewrites `health.json` while it waits for the next New York slot
(`F13F_LIVENESS_INTERVAL_SECONDS`, default 5 min). The alarm fires when that
beat is older than `F13F_HEALTH_STALE_MINUTES` (default 30), or when a slot
has no finished run after `F13F_POLL_GRACE_MINUTES` (default 45). The hours
between 18:00 and 09:00 are not, by themselves, an alarm.

During a filing wave (`filing_calendar.active_window()`, default deadline −2d to
+7d) alerts are queued to `data/realtime/notifications/queue/` and folded into a
digest instead of being sent one by one — 42 funds filed on 14 Aug 2026.
Outside a wave a lone filing goes out immediately.

```powershell
# Preview what the reporter would send, without sending it or touching the queue/markers
rtk python -m src.cli.notify_reporter --dry-run

# On the VPS
systemctl list-timers f8-heartbeat.timer
journalctl -u f8-heartbeat -f
```

Tuning is env vars. The shared schedule lives in `deploy/f8-poll.env`
(`F13F_POLL_TIMES`, `F13F_POLL_TIMEZONE`, `F13F_POLL_GRACE_MINUTES`,
`F13F_LIVENESS_INTERVAL_SECONDS`, `F13F_HEALTH_STALE_MINUTES`,
`F13F_HEARTBEAT_HOUR`). `F13F_HEARTBEAT_HOUR` is a wall hour in
`F13F_POLL_TIMEZONE` (default 08:00 New York), not the server's local hour.
Digest and reminder knobs stay on `f8-heartbeat.service`
(`F13F_DIGEST_MIN_AGE_MINUTES`, `F13F_DIGEST_MAX_PENDING`,
`F13F_REMINDER_DAYS_BEFORE`, `F13F_DASHBOARD_BASE_URL`). See `src/core/config.py`
for defaults. `F13F_POLL_INTERVAL_SECONDS` is ignored.

## Public demo

`https://13f.demos.noeinsolutions.com/` runs this dashboard read-only over
`demo/fixtures/13f_demo.duckdb`, a frozen four-quarter snapshot, behind an email
gate. `DEMO_MODE` is the kill switch: unset, nothing in `src/api/demo.py` runs
and the API reads the live database as always. Full detail, every env var and
how to refresh the snapshot: [docs/DEMO.md](docs/DEMO.md). Deployed with
`bash deploy-site.sh` (not `deploy.sh`, which is the live poller).

## Config

- Secrets come from the environment first, then `config_secret.py` — per variable, so a
  systemd `Environment=` line always beats a stale file. Use `config_secret.template.py`
  as the reference for the file.
- **`config_secret.py` is gitignored and must never be tracked.** A live
  `TELEGRAM_BOT_TOKEN` sat in this repo's *public* history from 2026-05-31 to 2026-09-15
  (and inside a committed `__pycache__/13f_alert.cpython-313.pyc` alongside it), which is
  how the bot's name, description and photo got changed by a stranger.
  `tests/test_no_committed_secrets.py` now fails the suite if either comes back.
- Required fields: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SEC_USER_AGENT`.
- `SEC_USER_AGENT` must be a real email to satisfy SEC requirements.

## High-Value Files

- `src/cli/main.py`: scheduled SEC poller and Telegram integration.
- `src/core/poll_schedule.py`: America/New_York slot clock and the alive/missed/dead judgment.
- `src/api/auto_update.py`: the same judgment for the dashboard's "Last automatic update" line (`GET /api/updates/status`).
- `src/cli/process_historical_13f.py`: historical catalog/holdings pipeline and dashboard DB refresh.
- `src/core/sec_client.py`: RSS + filing URL / accession / CIK extraction.
- `src/core/parser.py`: Information Table parsing; XML first, HTML fallback.
- `src/core/storage.py`: SQLite storage and accession lookup helpers.
- `src/core/diff.py`: portfolio diff helpers for Telegram and dashboard history views.
- `src/api/`: FastAPI JSON analytics API (no Streamlit imports).
- `frontend/`: React + Vite dashboard UI.
- `src/web/dashboard.py`: legacy Streamlit dashboard (no longer deployed on the Hetzner VPS; opt-in only locally via `python -m src.main dashboard-streamlit`).
- `deploy/f8-api.service`: FastAPI on 9002 on Hetzner, serving the API and the built React bundle (`src/api/static_site.py`).
- `deploy/f8-web.socket` + `f8-web.service`: socket on the Docker bridge (5173) and the proxy that forwards it to the API.
- `src/api/owner_login.py`: optional owner login (`F8_LOGIN_REQUIRED=1`).
- `src/api/service_token.py` + `src/api/routers/service.py`: the bot's token and its one read-only address.
- `src/core/telegram_commands.py` + `deploy/chat-refresh.sh`, `deploy/chat-rescan.sh`: Telegram chat commands for all three apps.
- `frontend/src/config/siblingApps.ts`, `frontend/src/components/SiblingApps.tsx`: links to SearchForAlpha and Congress Trading ([docs/cross-app-links.md](docs/cross-app-links.md)).
- `frontend/src/components/FundWatchlistTable.tsx`: on Fund Analysis, pick up to 10 long holdings and download them as a SearchForAlpha watchlist file.
- `deploy/f8-poll.env`: the three run times, shared by the poller and the reporter.
- `deploy/f8-screener.service`: long-running scheduler (stays up between the three New York runs).
- `deploy/f8-heartbeat.service` + `.timer`: the periodic reporter, every 10 min.
- `src/core/filing_calendar.py`: quarterly deadlines; decides when to batch.
- `src/core/report_builder.py`: the text of every message (pure, no I/O).
- `src/core/notification_state.py`: health file + alert queue shared with the reporter.
- `src/cli/notify_reporter.py`: digests, heartbeat, alarms, reminders.
- `src/core/hedge_funds_config.py`: tracked funds list.
- `src/api/demo.py`, `src/api/demo_mail.py`, `src/api/routers/demo.py`: public demo mode — email gate, frozen-snapshot settings, blocked routes.
- `demo/`: the demo's fixtures, its freeze script and `demo.json`. See [docs/DEMO.md](docs/DEMO.md).

## Rules

- When a task found something out (a result, a wrong assumption, a trap in the data), add a dated entry to [docs/diary.md](docs/diary.md) before reporting it done, failures included. Read it before investigating something that may already be answered. This repository is public: no personal data there.
- Match tracked funds by CIK only, never by fund name.
- `HoldingsParser` tries XML first, then HTML fallback.
- `paths.py` is the single source of truth for data paths and directory creation.
- `seen_filings` is written before Telegram notification; send failures must not cause re-processing.
- The CIK in `seen_filings` exists in both a padded and an unpadded spelling; normalize before counting distinct funds or deduping across discovery paths.
- Dashboard comparisons are normalized positions, not raw rows.
- Normalization key is CUSIP when present, otherwise `issuer_name|share_class|put_call`.
- `compute_portfolio_diff()` stays Telegram-friendly; dashboard history uses `compute_detailed_portfolio_diff()` and `compute_quarterly_history_transitions()`.

## Data Notes

- DuckDB `src/core/data/13f_dashboard.duckdb`, table `holdings`, is the canonical store for parsed holdings.
- SEC submissions/cache and historical catalog files are discovery metadata, not holdings truth.
- CSV exports and dashboard snapshots are derived/rebuildable artifacts.
- `processed_filings_tracking.json` is audit/optimization state only; DuckDB row coverage decides whether holdings exist.
- SQLite tables such as `seen_filings` and `statistics` remain realtime alert state; SQLite `holdings` is compatibility storage, not dashboard truth.
- If `diagnose-consistency` reports a small mismatch set, run `rtk python -m src.cli.process_historical_13f holdings --yes` and re-check; if mismatches are broad, open a separate repair backlog.

## Adding a Fund

Add a zero-padded 10-digit CIK entry to `src/core/hedge_funds_config.py`:

```python
'0001234567': 'Fund Name (Manager Name)',
```
