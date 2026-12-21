# Project Index

Use this file first when you need a fast mental model of the repo.

## What This Project Does

SEC 13F screener for tracked hedge funds. It polls SEC EDGAR at 09:00, 12:00 and 18:00 America/New_York, parses Information Tables, stores holdings, sends Telegram alerts, and serves a local React + FastAPI dashboard (legacy Streamlit remains available). Schedule detail: [docs/POLL_SCHEDULE.md](docs/POLL_SCHEDULE.md).

## Read First

1. [CLAUDE.md](CLAUDE.md) for the compact operating notes.
2. [README.md](README.md) for the user-facing workflow and launch commands.
3. [src/core/paths.py](src/core/paths.py) for the canonical data-path rules.
4. [ROADMAP.md](ROADMAP.md) for shipped vs open work, [CHANGELOG.md](CHANGELOG.md) for what changed when.

## Canonical Entrypoints

- [src/main.py](src/main.py): unified app entrypoint (`dashboard`, `web`, `dashboard-streamlit`, `alerts`).
- [src/api/](src/api/): FastAPI JSON analytics API.
- [frontend/](frontend/): React + Vite dashboard UI.
- [src/cli/main.py](src/cli/main.py): realtime poller and Telegram flow.
- [src/cli/process_historical_13f.py](src/cli/process_historical_13f.py): historical refresh and dashboard DB rebuild.
- [src/web/dashboard.py](src/web/dashboard.py): legacy Streamlit dashboard.
- [dashboard.bat](dashboard.bat): Windows launcher wrapper.
- [deploy.sh](deploy.sh): root Bash wrapper that forwards to the real deploy script.

## High-Value Modules

- [src/core/sec_client.py](src/core/sec_client.py): SEC RSS/submissions discovery and accession lookup.
- [src/core/parser.py](src/core/parser.py): XML-first holdings parsing with HTML fallback.
- [src/core/storage.py](src/core/storage.py): SQLite persistence and accession helpers.
- [src/core/diff.py](src/core/diff.py): portfolio diff and history helpers.
- [src/core/dashboard_snapshot.py](src/core/dashboard_snapshot.py): snapshot handling for dashboard reads on Windows.
- [src/core/dashboard_storage.py](src/core/dashboard_storage.py): dashboard storage access.
- [src/core/hedge_funds_config.py](src/core/hedge_funds_config.py): tracked fund CIK list.
- [src/core/notifier.py](src/core/notifier.py): Telegram notification plumbing.
- [src/core/telegram_commands.py](src/core/telegram_commands.py): chat commands (`/status`, `/refresh`, `/rescan`…); the only reader of the shared bot, dispatching to F9 and SearchForAlpha through `deploy/chat-*.sh`.
- [src/api/owner_login.py](src/api/owner_login.py): optional owner login, on with `F8_LOGIN_REQUIRED=1`.
- [src/api/service_token.py](src/api/service_token.py) + [routers/service.py](src/api/routers/service.py): the Noein Agents bot's token and its one read-only address.
- [src/api/static_site.py](src/api/static_site.py): serves the built React bundle from FastAPI when `F8_STATIC_DIR` is set (production and demo).
- [frontend/src/config/siblingApps.ts](frontend/src/config/siblingApps.ts) + [SiblingApps.tsx](frontend/src/components/SiblingApps.tsx): links to SearchForAlpha and Congress Trading — contract in [docs/cross-app-links.md](docs/cross-app-links.md).
- [frontend/src/components/FundWatchlistTable.tsx](frontend/src/components/FundWatchlistTable.tsx): exports up to 10 long holdings as a SearchForAlpha watchlist file.
- [src/web/dashboard.py](src/web/dashboard.py): Streamlit app entry and page orchestration.
- [src/web/data_service.py](src/web/data_service.py): dashboard data loading and query plumbing.
- [src/web/sql_queries.py](src/web/sql_queries.py): SQL used by the dashboard.
- [src/web/charts.py](src/web/charts.py): chart builders.
- [src/web/formatting.py](src/web/formatting.py): table and value formatting helpers.
- [src/web/instrument_transforms.py](src/web/instrument_transforms.py): instrument normalization/transforms.
- [src/web/diff_views.py](src/web/diff_views.py): diff view rendering helpers.
- [src/web/pages/overview.py](src/web/pages/overview.py), [src/web/pages/fund_detail.py](src/web/pages/fund_detail.py), [src/web/pages/fund_history.py](src/web/pages/fund_history.py), [src/web/pages/portfolio_diff.py](src/web/pages/portfolio_diff.py), [src/web/pages/holdings_search.py](src/web/pages/holdings_search.py): dashboard pages.

## Data Locations

- `data/`: main app data.
- `data/realtime/`: realtime outputs.
- `data/historical/`: historical catalog and holdings artifacts.
- `data/exports/`: exported CSVs.
- `cache/dashboard/`: per-process dashboard snapshots and fallback cache.
- `src/core/data/`: dashboard and holdings databases used by the app.

## Data Lineage / Source Of Truth

- DuckDB `holdings` in `src/core/data/13f_dashboard.duckdb` is canonical for parsed 13F holdings.
- SEC submissions, local SEC cache files, and the historical catalog are discovery metadata.
- CSV exports and dashboard snapshots are derived artifacts and can be rebuilt from canonical holdings.
- `processed_filings_tracking.json` is audit/optimization state only; it must not be treated as proof that holdings were saved.
- SQLite remains valid for realtime alert state such as `seen_filings`; its holdings table is compatibility storage, not the dashboard source of truth.

## Rules That Matter

- Match tracked funds by CIK only, never by fund name.
- `HoldingsParser` tries XML first, then HTML fallback.
- `src/core/paths.py` is the source of truth for data paths and directory creation.
- `seen_filings` is written before Telegram notification so send failures do not cause reprocessing.
- Dashboard comparisons use normalized positions, not raw rows.
- Normalization key is CUSIP when present, otherwise `issuer_name|share_class|put_call`.
- Dashboard history uses detailed diff helpers; Telegram uses the simpler diff helper.

## Common Commands

```powershell
python -m src.main dashboard
python -m src.main dashboard-streamlit
python -m src.main alerts
python -m src.cli.process_historical_13f full --yes
python -m src.cli.process_historical_13f export --export-scope both
rtk pytest tests/ -v
```

## Verified Recently

- `python -m src.main dashboard` starts cleanly.
- `rtk pytest tests/test_web_charts.py tests/test_web_instrument_transforms.py tests/test_web_sql_queries.py tests/test_web_formatting.py tests/test_dashboard_snapshot.py tests/test_diff.py -q` passes.

## Tests To Check First

- [tests/test_sec_client.py](tests/test_sec_client.py)
- [tests/test_parse_information_table.py](tests/test_parse_information_table.py)
- [tests/test_storage.py](tests/test_storage.py)
- [tests/test_diff.py](tests/test_diff.py)
- [tests/test_dashboard_snapshot.py](tests/test_dashboard_snapshot.py)
- [tests/test_web_charts.py](tests/test_web_charts.py)
- [tests/test_web_instrument_transforms.py](tests/test_web_instrument_transforms.py)
- [tests/test_web_sql_queries.py](tests/test_web_sql_queries.py)
- [tests/test_api_health.py](tests/test_api_health.py)
- [tests/test_owner_login.py](tests/test_owner_login.py)
- [tests/test_api_service_token.py](tests/test_api_service_token.py)
- [tests/test_telegram_commands.py](tests/test_telegram_commands.py)

## Troubleshooting Shortcuts

- If `run .\dashboard.bat` fails, do not use `run`; use `dashboard.bat` or `python -m src.main dashboard`.
- If the dashboard DB is stale or malformed, rebuild with `python -m src.cli.process_historical_13f full --yes` or `python -m src.main dashboard -RebuildDb`.
- If `diagnose-consistency` reports a small nonzero mismatch count, run `python -m src.cli.process_historical_13f holdings --yes` and re-run diagnostics; if mismatch volume is large, treat it as a data-repair backlog instead of unbounded same-session cleanup.
- If SEC parsing changes, start with [src/core/parser.py](src/core/parser.py) and [tests/test_parse_information_table.py](tests/test_parse_information_table.py).

## Adding A New Fund

Add a zero-padded 10-digit CIK entry in [src/core/hedge_funds_config.py](src/core/hedge_funds_config.py):

```python
'0001234567': 'Fund Name (Manager Name)',
```