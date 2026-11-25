# F8 13F Screener

For a compact repo map, see [PROJECT_INDEX.md](PROJECT_INDEX.md).

SEC 13F screener that:

- monitors SEC filings for tracked hedge funds (CIK-based matching),
- parses holdings (XML first, HTML fallback),
- stores realtime and historical data,
- sends Telegram alerts,
- serves a local React + FastAPI dashboard (legacy Streamlit still available).

## Quick Start (Windows PowerShell)

From the repository root:

```powershell
# 1) Activate venv
.\.venv\Scripts\Activate.ps1

# 2) Install dependencies
rtk pip install -r requirements.txt

# 3) Launch dashboard (React + FastAPI)
python -m src.main dashboard
```

Dashboard URLs:

- Web UI: http://localhost:5173
- API: http://localhost:9001

Legacy Streamlit (port 8502):

```powershell
python -m src.main dashboard-streamlit
```

## Canonical Entrypoints

Use these commands from the repo root:

```powershell
# Dashboard (React + FastAPI)
python -m src.main dashboard
python -m src.main web
npm start

# Legacy Streamlit
python -m src.main dashboard-streamlit

# Realtime alert poller
python -m src.main alerts

# Historical processing (DuckDB canonico)
python -m src.cli.process_historical_13f full --yes
```

Legacy Streamlit options:

```powershell
python -m src.main dashboard-streamlit -Port 8503
python -m src.main dashboard-streamlit -RebuildDb
python -m src.main dashboard-streamlit -RebuildDb -FullRefresh -Workers 2
```

Legacy wrapper (still supported):

```powershell
bash deploy.sh
.\dashboard.bat
```

## What The Dashboard Launcher Does

When you run `python -m src.main dashboard`, it starts:

- FastAPI on port 9001 (`python -m src.api`)
- Vite dev server on port 5173 (`frontend/`), proxying `/api` to the API

Legacy Streamlit (`python -m src.main dashboard-streamlit`) still uses the Windows restart script and opens port 8502.

## Common Workflows

Refresh dashboard data from SEC:

```powershell
python -m src.cli.process_historical_13f full --yes
```

Optional historical CSV export from DuckDB:

```powershell
python -m src.cli.process_historical_13f export --export-scope both
```

Run tests:

```powershell
rtk pytest tests/ -v
rtk pytest tests/test_sec_client.py -v
```

View cached filings:

```powershell
python -m src.cli.view_cached_filings
```

## Configuration

Set the three values below as environment variables, or put them in `config_secret.py`
using `config_secret.template.py` as reference. The environment wins per variable.

`config_secret.py` is gitignored. Never commit it, and never commit `__pycache__/` —
a compiled `.pyc` carries the same token in plain text. `tests/test_no_committed_secrets.py`
enforces both.

Required values:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `SEC_USER_AGENT` (must include a real contact email to satisfy SEC requirements)

## Poll schedule

The SEC poller (`python -m src.main alerts`, systemd unit `f8-screener`) runs
three times a day at **09:00, 12:00 and 18:00 America/New_York**. Those are
US Eastern wall times: EST (UTC−5) in winter and EDT (UTC−4) in summer. The
server's own timezone does not move them.

Change the times in `deploy/f8-poll.env` (`F13F_POLL_TIMES`,
`F13F_POLL_TIMEZONE`), then restart `f8-screener`. The same file feeds the
heartbeat reporter, so a gap between runs is not reported as a dead poller.
`F13F_POLL_INTERVAL_SECONDS` is ignored.

Host clock check, deploy commands, and what is slower than the old 120-second
loop: [docs/POLL_SCHEDULE.md](docs/POLL_SCHEDULE.md).

## Data Locations

- Main app data: `data/`
- Realtime outputs: `data/realtime/`
- Historical catalog/holdings: `data/historical/`
- Export CSVs: `data/exports/`
- Logs: `src/core/logs/`
- Dashboard DB snapshots/cache: `cache/dashboard/`

## Troubleshooting

If `run .\dashboard.bat` fails with a `Start-Process` path error:

- do not use `run` (it may map to NVM's `run.cmd`),
- use `python -m src.main dashboard` or `.\dashboard.bat` directly.

If dashboard fails to load in time:

- check the new Streamlit console window for stack traces,
- verify port availability (`8502` by default),
- retry with another port (`-Port 8503`).

If dashboard data looks stale or malformed:

- rebuild with `python -m src.main dashboard -RebuildDb`, or
- run full historical refresh with `python -m src.cli.process_historical_13f full --yes`.

## Repository Size Hygiene

Several runtime artifacts can grow past GitHub's 100 MB per-file limit and must stay out of the repo:

- `src/core/data/*.duckdb` and `*.db` — dashboard + SQLite runtime state
- `cache/dashboard/*.snapshot.duckdb` — dashboard server snapshots
- `data/*.duckdb`, `data/*.db`, `data/exports/*.csv`, `src/core/data/historical/holdings/*.csv` — runtime + export CSVs

These are all covered by `.gitignore`. If a large file slips into history and `git push` is rejected:

```powershell
# Find oversized blobs
git rev-list --objects --all |
  git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' |
  Where-Object { ($_ -split ' ')[0] -eq 'blob' -and [int64]($_ -split ' ')[2] -gt 100MB }

# Strip them from history (single-contributor only; rewrites SHAs)
git filter-repo --invert-paths --path <file> --force
git push origin main --force
```

After a forced history rewrite, GitHub retains unreachable objects for ~14 days. To reclaim that quota immediately, contact GitHub support and ask them to run `git gc --prune=now --aggressive` on the repo.

## Project Layout (High Value)

- `src/main.py`: unified command entrypoint (`dashboard`, `alerts`)
- `src/cli/main.py`: scheduled SEC poller (09:00, 12:00, 18:00 America/New_York) and Telegram integration
- `src/cli/process_historical_13f.py`: historical pipeline + dashboard DB refresh
- `src/core/sec_client.py`: SEC feed/submissions access and ID extraction
- `src/core/parser.py`: information table parsing
- `src/core/storage.py`: SQLite persistence
- `src/web/dashboard.py`: Streamlit dashboard
