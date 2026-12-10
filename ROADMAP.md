# F8 F13 Screener — Roadmap

Where the project stands, in one page. `[x]` is shipped and in the repo today; `[ ]` is open work.
Rebuilt from the git history on 2026-12-08; details behind the ticks live in
[CHANGELOG.md](CHANGELOG.md) (what changed) and [product.md](product.md) (what the product does).

## 1. Core screener <!-- due: 2025-11-30 -->

- [x] 1.1 Poll SEC EDGAR for 13F-HR filings and keep only the tracked funds, matched by CIK <!-- size: M; done: 2025-10-21 -->
- [x] 1.2 Tracked list of the top hedge funds with their CIKs <!-- size: S; done: 2025-10-22 -->
- [x] 1.3 Five years of 13F history per fund, with a cache that skips filings already downloaded <!-- size: L; done: 2025-10-22 -->
- [x] 1.4 Information Table parser, XML first with HTML fallback <!-- size: M; done: 2025-11-30 -->
- [x] 1.5 Desktop GUI for the historical pipeline and a cached-filings viewer <!-- size: M; done: 2025-10-23 -->

## 2. Alerts and storage <!-- due: 2026-05-31 -->

- [x] 2.1 Telegram alerts with the quarter-over-quarter portfolio diff <!-- size: M; done: 2026-05-10 -->
- [x] 2.2 Telegram control commands (immediate poll, status) <!-- size: S; done: 2026-05-10 -->
- [x] 2.3 DuckDB as the canonical holdings store, SQLite kept for alert state <!-- size: L; done: 2026-05-31 -->
- [x] 2.4 Per-process dashboard snapshots so readers never lock the writer <!-- size: M; done: 2026-05-19 -->
- [x] 2.5 One-command deploy to the Hetzner VPS with optional DB rebuild <!-- size: M; done: 2026-06-02 -->

## 3. Dashboard <!-- due: 2026-07-31 -->

- [x] 3.1 Overview, fund detail, fund history, portfolio diff and holdings search pages <!-- size: L; done: 2026-05-31 -->
- [x] 3.2 Fund Analysis with position insights <!-- size: M; done: 2026-06-01 -->
- [x] 3.3 Consensus Trends across funds, with ticker enrichment <!-- size: M; done: 2026-06-01 -->
- [x] 3.4 Move from Streamlit to React + FastAPI (Streamlit kept as local opt-in) <!-- size: XL; done: 2026-06-29 -->
- [x] 3.5 Holdings search by ticker, with a link per ticker <!-- size: S; done: 2026-07-05 -->
- [x] 3.6 Manual refresh from the dashboard, run in its own systemd scope <!-- size: S; done: 2026-07-22 -->
- [x] 3.7 Filing calendar in the sidebar <!-- size: S; done: 2026-07-24 -->

## 4. Reliability <!-- due: 2026-07-31 -->

- [x] 4.1 Retry DuckDB connections on a conflicting lock <!-- size: S; done: 2026-07-21 -->
- [x] 4.2 Repoint eight dead fund CIKs; the poller survives SEC outages <!-- size: S; done: 2026-07-25 -->
- [x] 4.3 Exact filing dedup instead of a recency window <!-- size: S; done: 2026-07-27 -->

## 5. Production and public demo <!-- due: 2026-09-30 -->

- [x] 5.1 Public read-only demo over a frozen four-quarter snapshot, behind an email gate <!-- size: L; done: 2026-09-12 -->
- [x] 5.2 Live dashboard at 13f.noeinsolutions.com behind a login <!-- size: M; done: 2026-09-12 -->
- [x] 5.3 Sharper Telegram alerts: one headline per filing, digests during filing waves, silent heartbeat <!-- size: M; done: 2026-09-12 -->
- [x] 5.4 Remove the leaked bot token from the repo and fail the suite if a secret is committed again <!-- size: S; done: 2026-09-15 -->

## 6. Schedule and sibling apps <!-- due: 2026-11-30 -->

- [x] 6.1 Poll SEC at 09:00, 12:00 and 18:00 New York time instead of every 120 s <!-- size: M; done: 2026-11-25 -->
- [x] 6.2 `/refresh` and `/rescan` chat commands that also reach Congress Trading and the SearchForAlpha digest <!-- size: M; done: 2026-11-26 -->
- [x] 6.3 Owner login shared with SearchForAlpha and Congress Trading, plus the Apps menu linking the three on a ticker <!-- size: M; done: 2026-11-26 -->
- [x] 6.4 Production serves the built React bundle from FastAPI instead of the Vite dev server <!-- size: S; done: 2026-11-27 -->
- [x] 6.5 Export long holdings from Fund Analysis as a SearchForAlpha watchlist <!-- size: S; done: 2026-11-28 -->

## 7. Backlog

No open work is recorded yet. Known limits are listed in [product.md](product.md#current-limitations--boundaries);
add a task here when one of them becomes a plan.
