"""
Re-read from SEC the filings that were stored without any share count.

Until December 2026 the XML reader looked for ``shrsOrPrn`` where SEC writes
``shrsOrPrnAmt``, so every filing it read was saved with shares, the SH/PRN type
and the raw share text empty. This finds those filings and replaces their rows
in both databases:

* the dashboard DuckDB, which the site and the Noein Agents bot read;
* the poller's SQLite, whose rows are the "previous quarter" of the next
  Telegram alert. Left without shares, that alert would report no share changes.

It sends nothing: no notifier is imported, and ``seen_filings`` and the alert
queue are never touched, so the poller keeps treating these filings as handled.

A filing is replaced only when the re-read table has the same number of rows and
the same total value as the stored one, and every row has a share count.
Otherwise its rows stay as they are and the run ends with exit code 1. It can be
run again: repaired filings are no longer selected.

Usage::

    python -m src.cli.repair_missing_shares --dry-run
    python -m src.cli.repair_missing_shares
"""
from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from src.cli.backfill_filing_metadata import RateLimiter, resolve_user_agent
from src.core.dashboard_storage import DashboardStorage
from src.core.parser import HoldingsParser
from src.core.paths import DASHBOARD_DB_FILE, HOLDINGS_DB_FILE
from src.core.storage import Storage

# Each filing takes two requests (index page, table); SEC allows ten a second.
MAX_FILINGS_PER_SECOND = 2

# Same query for both databases, so each keeps its own spelling of the CIK and dates.
FILINGS_WITHOUT_SHARES_SQL = """
    SELECT
        accession_number,
        MAX(fund_name) AS fund_name,
        MAX(fund_cik) AS fund_cik,
        MAX(filing_date) AS filing_date,
        MAX(filing_url) AS filing_url,
        MAX(acceptance_datetime) AS acceptance_datetime,
        COUNT(*) AS row_count,
        SUM(value_usd) AS total_value
    FROM holdings
    WHERE TRIM(COALESCE(accession_number, '')) <> ''
      AND TRIM(COALESCE(filing_url, '')) <> ''
    GROUP BY accession_number
    HAVING COUNT(shares) = 0
    ORDER BY MAX(filing_date) DESC, accession_number
"""


@dataclass
class RepairSummary:
    selected: int = 0
    repaired: int = 0
    failed: Dict[str, str] = field(default_factory=dict)


def _rows_without_shares(storage) -> Dict[str, dict]:
    with storage._get_connection() as conn:  # noqa: SLF001 (same package, read-only query)
        cursor = conn.execute(FILINGS_WITHOUT_SHARES_SQL)
        names = [column[0] for column in cursor.description]
        rows = [dict(zip(names, tuple(row))) for row in cursor.fetchall()]
    return {row['accession_number']: row for row in rows}


def _problem(stored: dict, holdings: List[dict]) -> Optional[str]:
    """Why the re-read table must not replace the stored rows, or None."""
    if not holdings:
        return 'table not readable'
    if any(holding.get('shares') is None for holding in holdings):
        return 'some rows still have no share count'
    if len(holdings) != stored['row_count']:
        return f"{len(holdings)} rows read, {stored['row_count']} stored"
    total = sum(holding.get('value') or 0 for holding in holdings)
    if total != int(stored['total_value'] or 0):
        return f"total value {total} read, {stored['total_value']} stored"
    return None


def run_repair(
    storages: List,
    parser,
    *,
    limit: Optional[int] = None,
    dry_run: bool = False,
    rate_limiter: Optional[RateLimiter] = None,
    out: Callable[[str], None] = print,
) -> RepairSummary:
    """Repair every filing without shares in any of ``storages``; one bad filing never stops the rest."""
    limiter = rate_limiter or RateLimiter(MAX_FILINGS_PER_SECOND)
    pending = [(storage, _rows_without_shares(storage)) for storage in storages]
    accessions = list(dict.fromkeys(accession for _, rows in pending for accession in rows))
    if limit is not None:
        accessions = accessions[:limit]
    summary = RepairSummary(selected=len(accessions))
    out(f"Filings without share counts: {len(accessions)}")

    for index, accession in enumerate(accessions, start=1):
        targets = [(storage, rows[accession]) for storage, rows in pending if accession in rows]
        first = targets[0][1]
        try:
            limiter.wait()
            _, holdings = parser.parse_filing_holdings(first['filing_url'])
            problem = next(filter(None, (_problem(stored, holdings) for _, stored in targets)), None)
            if problem is None and not dry_run:
                for storage, stored in targets:
                    storage.save_holdings(
                        holdings,
                        stored['fund_name'],
                        stored['fund_cik'],
                        stored['filing_date'],
                        accession,
                        stored['filing_url'],
                        acceptance_datetime=stored['acceptance_datetime'],
                    )
        except Exception as exc:  # noqa: BLE001
            problem = f"{type(exc).__name__}: {exc}"

        if problem is None:
            summary.repaired += 1
        else:
            summary.failed[accession] = problem
        status = f"LEFT AS IS ({problem})" if problem else ('ok, would replace' if dry_run else 'repaired')
        out(f"  {index}/{len(accessions)} {accession} {first['fund_name']}: {first['row_count']} rows, {status}")

    verb = 'can be repaired' if dry_run else 'repaired'
    out(f"{summary.repaired} {verb}, {len(summary.failed)} left as is" + (' (dry run, nothing written)' if dry_run else ''))
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    arg_parser = argparse.ArgumentParser(
        prog='python -m src.cli.repair_missing_shares',
        description='Re-read from SEC the filings stored without share counts. Sends no alerts.',
    )
    arg_parser.add_argument('--dry-run', action='store_true', help='download and compare, write nothing')
    arg_parser.add_argument('--limit', type=int, default=None, help='process at most N filings')
    args = arg_parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        arg_parser.error('--limit must be a positive number')

    # Fund names are not all ASCII; don't let a Windows code page end the run.
    reconfigure = getattr(sys.stdout, 'reconfigure', None)
    if callable(reconfigure):
        reconfigure(encoding='utf-8')
    logging.basicConfig(level=logging.WARNING, format='%(levelname)s %(name)s: %(message)s')

    user_agent = resolve_user_agent()
    if not user_agent:
        print('SEC_USER_AGENT is not set (config_secret.py or environment).', file=sys.stderr)
        return 2
    if not Path(DASHBOARD_DB_FILE).exists():
        print(f'Dashboard database not found: {DASHBOARD_DB_FILE}', file=sys.stderr)
        return 2

    storages: List = [DashboardStorage(Path(DASHBOARD_DB_FILE), read_only=args.dry_run)]
    if Path(HOLDINGS_DB_FILE).exists():
        storages.append(Storage(Path(HOLDINGS_DB_FILE)))
    summary = run_repair(storages, HoldingsParser(user_agent), limit=args.limit, dry_run=args.dry_run)
    return 1 if summary.failed else 0


if __name__ == '__main__':
    sys.exit(main())
