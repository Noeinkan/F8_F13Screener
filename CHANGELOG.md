# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The project has no
version numbers: each section is dated by its last change. Entries before
2026-11 were rebuilt from the git history on 2026-12-08 and are summarised.

## 2026-12-27

### Changed
- The daily "Screener attivo" message is off (`F13F_ENABLE_HEARTBEAT=false` in
  `deploy/f8-poll.env`). The dead-poller, missed-run and SEC alarms are unchanged, and `/refresh`
  still sends the line on request. Live after `deploy/deploy.sh`.

## 2026-12-25

### Fixed
- **Share counts missing from filings read as XML** (NOI-115 G11). The parser looked for
  `shrsOrPrn`; SEC names the element `shrsOrPrnAmt`, so shares, the SH/PRN type and the raw share
  text were saved empty. The hand-written test files had the same wrong name; the suite now also
  reads a table exactly as filed.

### Added
- `python -m src.cli.repair_missing_shares` (`--dry-run` first): re-reads from SEC the filings
  stored without shares and replaces their rows in DuckDB and in the poller's SQLite. It sends no
  alerts and does not touch `seen_filings`.

## 2026-12-21

### Added
- **A read-only address for the Noein Agents bot** (NOI-115 G10):
  `GET /api/service/holdings/search`, the same answer as `/api/holdings/search`. It is the only
  address outside the nginx password; F8 demands `F8_SERVICE_TOKEN` there
  (`Authorization: Bearer`, 32+ characters) and refuses every request while it is unset. The
  search page keeps its own address and the password (`src/api/service_token.py`). Live after
  `deploy/deploy.sh`, then `deploy/edge-install.sh`.

## 2026-12-20

### Added
- **Holdings search answers in numbers too** (NOI-115, finance data contract v1).
  `GET /api/holdings/search` rows now carry `value_usd` (dollars after the filing's multiplier,
  the number the `Value` text is formatted from) and `shares` (the raw count), `null` when the
  filing has none. The page's tables still show only the formatted columns.
- **`data_updated_at` on the holdings search**: when the scheduled poller last finished a run,
  the same moment as the "Last automatic update" line, or `null` before the first run.

## 2026-12-12

### Added
- **"Last automatic update" line** under the Refresh button, with the next run; red with the
  reason when a scheduled run was missed or failed (`src/api/auto_update.py`,
  `GET /api/updates/status`). Same judgment as the Telegram alarms. `f8-api` now loads
  `deploy/f8-poll.env` so both use the same run times.

### Fixed
- **A small amendment no longer replaces a fund's portfolio.** The poller never stored the
  quarter and form type of a filing, so a 13F-HR/A was not merged into the quarter it corrects
  (Farallon, 16 Nov 2026: 2 rows shown instead of 116). It now stores both, and after each run
  reads the missing cover pages from SEC, up to 1,000 filings at a time, newest first.
- A refresh that could not start froze the refresh endpoints until the API was restarted.

## 2026-11-28

### Added
- **Telegram chat commands `/refresh` and `/rescan`** (`src/core/telegram_commands.py`).
  `/refresh` sends the latest state of all three products to the Alpha Alerts channel again;
  `/rescan` redoes the analysis: it wakes the SEC poll and starts Congress Trading's nightly
  job out of schedule (which chains the SearchForAlpha digest), new items only. `f8-screener` is the only process that reads the shared bot's
  messages (a second reader gets HTTP 409 from Telegram), so it reaches Congress Trading and
  the SearchForAlpha digest through `deploy/chat-refresh.sh` and `deploy/chat-rescan.sh`.
- **Owner login** (`src/api/owner_login.py`): one email + password, the same hash as
  SearchForAlpha and Congress Trading, on with `F8_LOGIN_REQUIRED=1`. A half-configured
  login refuses to start; five wrong tries lock the form for 15 minutes.
- **Apps menu** linking SearchForAlpha and Congress Trading on the current ticker
  (`frontend/src/config/siblingApps.ts`). Owner only, never towards a demo. The contract
  shared by the three repos is [docs/cross-app-links.md](docs/cross-app-links.md).
- **SearchForAlpha watchlist export** on Fund Analysis: tick up to 10 long holdings and
  download them as a file SearchForAlpha imports (`FundWatchlistTable.tsx`).
- Commercial audit ([COMMERCIAL.md](COMMERCIAL.md)).

### Changed
- **SEC is polled at 09:00, 12:00 and 18:00 America/New_York**, not every 120 s
  (`deploy/f8-poll.env`, [docs/POLL_SCHEDULE.md](docs/POLL_SCHEDULE.md)). The reporter's
  dead-poller alarm now judges against those slots.
- **Production serves the built dashboard.** `deploy.sh` builds the frontend; FastAPI serves
  the bundle and `/api` on 9002; `f8-web.socket` + a socket proxy replace the Vite dev
  server on the Docker bridge. The deploy fails if the bridge does not return the built page.
- Fund Analysis bar chart is interactive; table styling reworked.

## 2026-10-18

### Changed
- Overview charts and styles reworked; consensus analytics faster; shares-flow colours.
- `ChangeTables` and `InfoTip` components removed.

### Fixed
- Frontend build: Node's `global` aliased to `globalThis` for the plotly dependencies.

## 2026-09-17

### Added
- **Public demo** at 13f.demos.noeinsolutions.com: read-only over a frozen four-quarter
  snapshot, behind an email gate (`DEMO_MODE`, [docs/DEMO.md](docs/DEMO.md)).
- **Live dashboard** at 13f.noeinsolutions.com behind a login on the shared nginx edge.
- Report builder for every Telegram message (`src/core/report_builder.py`): one headline per
  filing, digests during filing waves, a silent heartbeat, links that open.

### Security
- `config_secret.py` and a committed `.pyc` carried the bot token in public history; both are
  untracked and `tests/test_no_committed_secrets.py` fails the suite if they return.

## 2026-07-27

### Added
- Filing calendar in the sidebar; manual refresh from the dashboard; holdings search by ticker.
- Donation button.

### Fixed
- DuckDB connections retry on a conflicting lock; orphan snapshots pruned at startup.
- Eight dead fund CIKs repointed; the poller no longer crashes on SEC outages.
- Filing dedup is exact instead of a recency window.
- Ticker search reads the snapshot, not the live writer database.

## 2026-07-02

### Changed
- **Dashboard moved to React + FastAPI** (`frontend/`, `src/api/`); Streamlit stays as a local
  opt-in. Startup hardening and `python -m src.main status`.

## 2026-06-02

### Added
- Consensus Trends dashboard, ticker enrichment, Fund Analysis with position insights.
- Overview exports (full holdings, latest snapshot); filtered daily summary.
- Deploy script derives the repository URL and accepts an optional GitHub token.

### Changed
- DuckDB is the canonical holdings store; the historical CSV is optional.

## 2026-05-19

### Added
- Telegram alerts with the portfolio diff, and control commands.
- DuckDB dashboard database and per-process snapshots.
- Streamlit dashboard and its systemd service.

## 2025-11-30

### Added
- First screener: SEC EDGAR polling, the tracked fund list by CIK, five years of 13F history
  with a download cache, the Information Table parser (XML, HTML fallback), CSV tracker and a
  desktop GUI.
