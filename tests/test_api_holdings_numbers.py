"""The holdings search as the Noein Agents bot reads it (NOI-115 finance contract v1).

G2: each row carries ``value_usd`` (dollars after the filing's multiplier) and
``shares`` as numbers next to the display text. G4: ``data_updated_at``.
The database is replaced by a fixed frame, so nothing depends on what is on disk.
"""

from __future__ import annotations

from types import SimpleNamespace

import pandas as pd
import pytest

from src.api import auto_update
from src.api.routers import holdings
from src.web.formatting import fmt_value_dollars


@pytest.fixture
def fixed_search(monkeypatch):
    rows = pd.DataFrame(
        [
            {"Issuer": "BERKSHIRE HATHAWAY INC", "CUSIP": "084670702", "Fund": "Fund A",
             "Filing Date": "2026-11-14", "Put/Call": None, "Shares": 200_000,
             "Value ($000s)": 84_000, "Accession": "0000000001-26-000001"},
            {"Issuer": "BERKSHIRE HATHAWAY INC", "CUSIP": "084670702", "Fund": "Fund B",
             "Filing Date": "2026-11-13", "Put/Call": None, "Shares": None,
             "Value ($000s)": None, "Accession": "0000000002-26-000001"},
        ]
    )
    monkeypatch.setattr(holdings, "get_dashboard_db_state", lambda: ("unused.duckdb", 0, None))
    monkeypatch.setattr(holdings, "resolve_search_tickers_by_term", lambda q, read_db_path=None: {})
    monkeypatch.setattr(holdings, "query", lambda sql, params: rows.copy())
    monkeypatch.setattr(holdings, "add_ticker_column", lambda df: df.assign(Ticker="BRK-B"))
    monkeypatch.setattr(holdings, "add_instrument_type_column", lambda df: df.assign(Type="Stock"))
    monkeypatch.setattr(holdings, "data_updated_at", lambda: "2026-12-19T18:05:00-05:00")


def test_rows_carry_numbers_next_to_text(fixed_search):
    payload = holdings._search_holdings("BRK-B", 100)
    for key in ("latest_by_fund", "all_rows"):
        fund_a = next(r for r in payload[key] if r["Fund"] == "Fund A")
        assert fund_a["shares"] == 200_000
        assert fund_a["Shares"] == "200,000"
        assert isinstance(fund_a["value_usd"], float)
        # The number is the one the text was formatted from: no second calculation.
        assert fmt_value_dollars(fund_a["value_usd"]) == fund_a["Value"]


def test_missing_numbers_are_null_not_zero(fixed_search):
    payload = holdings._search_holdings("BRK-B", 100)
    fund_b = next(r for r in payload["all_rows"] if r["Fund"] == "Fund B")
    assert fund_b["shares"] is None
    assert fund_b["value_usd"] is None
    assert fund_b["Shares"] == "-"


def test_data_updated_at_in_every_answer(fixed_search, monkeypatch):
    assert holdings._search_holdings("BRK-B", 100)["data_updated_at"] == "2026-12-19T18:05:00-05:00"
    monkeypatch.setattr(holdings, "query", lambda sql, params: pd.DataFrame())
    empty = holdings._search_holdings("NOPE", 100)
    assert empty["total_matches"] == 0
    assert empty["data_updated_at"] == "2026-12-19T18:05:00-05:00"


def test_data_updated_at_is_none_before_any_run(monkeypatch):
    monkeypatch.setattr(
        auto_update.notification_state, "read_health", lambda: SimpleNamespace(last_cycle_at=None)
    )
    assert auto_update.data_updated_at() is None
