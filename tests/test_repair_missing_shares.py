from pathlib import Path

import pytest

from src.cli.repair_missing_shares import run_repair
from src.core.dashboard_storage import DashboardStorage
from src.core.diff import compute_portfolio_diff
from src.core.parser import HoldingsParser
from src.core.storage import Storage

TABLE = Path(__file__).parent / 'fixtures' / 'infotable' / 'sec_real_0000904454-26-000248.xml'
ACCESSION = '0000904454-26-000248'
URL = f'https://www.sec.gov/Archives/edgar/data/1/000090445426000248/{ACCESSION}-index.htm'


class NoWaitLimiter:
    def wait(self):
        pass


class FakeParser:
    def __init__(self, holdings):
        self.holdings = holdings
        self.urls = []

    def parse_filing_holdings(self, url):
        self.urls.append(url)
        return url, self.holdings


def _holdings():
    return HoldingsParser('test@example.com').parse_information_table_content(TABLE.read_bytes())


def _without_shares(holdings):
    return [{**holding, 'shares': None, 'shares_raw': '', 'sh_prn': ''} for holding in holdings]


@pytest.fixture()
def stores(tmp_path):
    """Both databases holding one filing saved the way the old reader left it."""
    duck = DashboardStorage(tmp_path / 'dashboard.duckdb')
    lite = Storage(tmp_path / 'holdings.db')
    broken = _without_shares(_holdings())
    duck.save_holdings(broken, 'MFN Partners', '0001', '2026-11-16', ACCESSION, URL,
                       acceptance_datetime='2026-11-16T16:05:00', form_type='13F-HR', period_of_report='2026-09-30')
    lite.save_holdings(broken, 'MFN Partners', '1', '2026-11-16', ACCESSION, URL,
                       acceptance_datetime='2026-11-16T16:05:00')
    lite.mark_filing_seen(f'filing:1:{ACCESSION}', 'MFN Partners', '1', '2026-11-16', matched=True)
    return duck, lite


def _seen(lite):
    with lite._get_connection() as conn:
        return [tuple(row) for row in conn.execute('SELECT * FROM seen_filings').fetchall()]


def _repair(stores, holdings, **kwargs):
    return run_repair(list(stores), FakeParser(holdings), rate_limiter=NoWaitLimiter(), out=lambda _: None, **kwargs)


def test_repairs_both_databases_and_keeps_the_filing_identity(stores):
    duck, lite = stores
    seen_before = _seen(lite)

    summary = _repair(stores, _holdings())

    assert (summary.selected, summary.repaired, summary.failed) == (1, 1, {})
    rows = duck.query_df('SELECT shares, shares_raw, sh_prn, fund_cik, acceptance_datetime FROM holdings ORDER BY shares')
    assert rows['shares'].tolist() == [400000, 2400000]
    assert rows['shares_raw'].tolist() == ['400000', '2400000']
    assert set(rows['sh_prn']) == {'SH'}
    assert set(rows['acceptance_datetime']) == {'2026-11-16T16:05:00'}
    filing = duck.query_df('SELECT form_type, period_of_report, is_effective FROM filings').iloc[0]
    assert (filing['form_type'], filing['period_of_report'], bool(filing['is_effective'])) == ('13F-HR', '2026-09-30', True)
    # The poller looks the previous filing up by its own spelling of the CIK.
    assert lite.get_latest_accessions_for_fund('1', limit=1)[0]['accession_number'] == ACCESSION
    assert sorted(p['shares'] for p in lite.get_holdings_by_accession(ACCESSION).values()) == [400000, 2400000]
    # What stops an old alert from going out again.
    assert _seen(lite) == seen_before


def test_next_quarter_alert_sees_share_changes_only_after_the_repair(stores):
    _, lite = stores
    next_quarter = {
        key: {**position, 'shares': 4_800_000}
        for key, position in lite.get_holdings_by_accession(ACCESSION).items()
    }
    assert compute_portfolio_diff(lite.get_holdings_by_accession(ACCESSION), next_quarter)['increased'] == []

    _repair(stores, _holdings())

    assert len(compute_portfolio_diff(lite.get_holdings_by_accession(ACCESSION), next_quarter)['increased']) == 2


def test_repaired_shares_correct_a_filing_reported_in_thousands(tmp_path):
    # After January 2023 a filing without shares is assumed to be in dollars.
    duck = DashboardStorage(tmp_path / 'dashboard.duckdb')
    thousands = [{**holding, 'value': 100, 'shares': 1000} for holding in _holdings()]
    duck.save_holdings(_without_shares(thousands), 'F', '1', '2026-11-16', ACCESSION, URL)
    assert duck.query_df('SELECT value_multiplier FROM filings').iloc[0, 0] == 1

    _repair([duck], thousands)

    assert duck.query_df('SELECT value_multiplier FROM filings').iloc[0, 0] == 1000


@pytest.mark.parametrize('reread', [
    [],
    _holdings()[:1],
    [{**holding, 'value': 1} for holding in _holdings()],
    _without_shares(_holdings()),
])
def test_leaves_the_rows_alone_when_the_reread_does_not_match(stores, reread):
    duck, lite = stores

    summary = _repair(stores, reread)

    assert summary.repaired == 0
    assert list(summary.failed) == [ACCESSION]
    assert duck.query_df('SELECT COUNT(*), COUNT(shares) FROM holdings').iloc[0].tolist() == [2, 0]
    assert len(lite.get_holdings_by_accession(ACCESSION)) == 2


def test_dry_run_writes_nothing_and_a_second_run_finds_nothing(stores):
    duck, _ = stores

    assert _repair(stores, _holdings(), dry_run=True).repaired == 1
    assert duck.query_df('SELECT COUNT(shares) FROM holdings').iloc[0, 0] == 0

    _repair(stores, _holdings())
    assert _repair(stores, _holdings()).selected == 0


def test_never_imports_the_notifier():
    source = (Path(__file__).parents[1] / 'src' / 'cli' / 'repair_missing_shares.py').read_text(encoding='utf-8')
    imports = [line for line in source.splitlines() if line.startswith(('import ', 'from '))]
    assert not [line for line in imports if 'notif' in line or 'src.cli.main' in line]
