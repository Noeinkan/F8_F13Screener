"""The "Last automatic update" line, and the metadata the scheduled run must store."""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest

from src.api import auto_update, refresh
from src.cli.backfill_filing_metadata import run_backfill
from src.cli.main import FilingProcessor
from src.core import notification_state
from src.core.dashboard_storage import DashboardStorage

NY = ZoneInfo("America/New_York")


def at(hour, minute=0, day=12):
    return datetime(2026, 12, day, hour, minute, tzinfo=NY)


@pytest.fixture(autouse=True)
def health_file(tmp_path, monkeypatch):
    monkeypatch.setattr(notification_state, "NOTIFY_HEALTH_FILE", tmp_path / "health.json")


def test_unknown_before_any_run():
    result = auto_update.status(at(10))
    assert result["state"] == "unknown"
    assert result["last_success_at"] is None


def test_a_finished_run_is_ok_and_names_the_next_one():
    notification_state.record_cycle({}, now=at(9, 1))
    notification_state.record_liveness(at(9, 59))

    result = auto_update.status(at(10))

    assert result["state"] == "ok"
    assert result["last_success_at"] == at(9, 1).isoformat()
    assert result["next_run_at"] == at(12).isoformat()


def test_sec_outage_keeps_the_last_good_time():
    notification_state.record_cycle({}, now=at(9, 1))
    notification_state.record_cycle_degraded({}, "SEC giù", now=at(12, 1))

    result = auto_update.status(at(12, 5))

    assert result["state"] == "failed"
    assert result["last_success_at"] == at(9, 1).isoformat()


def test_a_stopped_poller_is_reported_without_a_next_run():
    notification_state.record_cycle({}, now=at(9, 1))

    result = auto_update.status(at(11))

    assert result["state"] == "missed"
    assert result["next_run_at"] is None


def test_a_slot_that_never_ran_is_missed():
    notification_state.record_cycle({}, now=at(9, 1))
    notification_state.record_liveness(at(13, 55))

    assert auto_update.status(at(14))["state"] == "missed"


def test_refresh_that_cannot_start_reports_the_error_instead_of_hanging(monkeypatch, tmp_path):
    def no_process(command, log_path):
        raise OSError("no such file")

    monkeypatch.setattr(refresh, "_spawn_subprocess", no_process)
    monkeypatch.setattr(refresh, "_log_dir", lambda: tmp_path)
    outcome = {}

    def call():
        try:
            refresh.start_refresh()
        except RuntimeError as exc:
            outcome["error"] = str(exc)

    worker = threading.Thread(target=call, daemon=True)
    worker.start()
    worker.join(timeout=5)
    try:
        assert "no such file" in outcome.get("error", "still hanging")
    finally:
        refresh._history.clear()


# ---------------------------------------------------------------------------
# Amendments: the scheduled run must store what folds them into their quarter
# ---------------------------------------------------------------------------


def _rows(count):
    return [
        {"issuer_name": f"Issuer {i}", "cusip": f"{i:09d}", "value": 10_000, "shares": 100, "sh_prn": "SH"}
        for i in range(count)
    ]


def _processor(storage):
    processor = FilingProcessor.__new__(FilingProcessor)
    processor.logger = logging.getLogger("test_auto_update")
    processor.config = MagicMock(sec_user_agent="Test test@example.com")
    processor.sec_client = MagicMock()
    processor.parser = MagicMock()
    processor.storage = MagicMock()
    processor.storage.get_latest_accessions_for_fund.return_value = []
    processor.dashboard_storage = storage
    return processor


def _ingest(processor, accession, rows, form, filed):
    processor.sec_client.extract_accession_number.return_value = accession
    processor.parser.parse_filing_holdings.return_value = ("u", _rows(rows))
    saved, _ = processor._process_holdings(
        f"https://www.sec.gov/Archives/edgar/data/909661/{accession}/", "Filer", "Fund", "0000909661",
        filed, acceptance_datetime=filed, form=form, report_date="2026-09-30",
    )
    assert saved is True


COVER = b"""<edgarSubmission><headerData><submissionType>13F-HR/A</submissionType>
<periodOfReport>09-30-2026</periodOfReport></headerData><formData><coverPage><isAmendment>true</isAmendment>
<amendmentInfo><amendmentType>NEW HOLDINGS</amendmentType></amendmentInfo></coverPage></formData></edgarSubmission>"""


def test_a_small_amendment_does_not_replace_the_fund_portfolio(tmp_path, monkeypatch):
    """Farallon, 16 Nov 2026: 116 positions, then a 2-line amendment shown as the whole fund."""
    storage = DashboardStorage(tmp_path / "dash.duckdb")
    processor = _processor(storage)
    _ingest(processor, "0000908834-26-000540", 116, "13F-HR", "2026-11-16T10:00:00")
    _ingest(processor, "0000908834-26-000546", 2, "13F-HR/A", "2026-11-16T11:00:00")

    session = MagicMock()
    session.get.return_value = MagicMock(status_code=200, content=COVER)
    monkeypatch.setattr("src.cli.main.requests.Session", lambda: MagicMock(__enter__=lambda s: session, __exit__=lambda *a: False))
    processor._fill_missing_metadata()

    view = storage.query_df("SELECT accession_number, COUNT(*) n FROM holdings_effective GROUP BY 1")
    assert view.to_dict("records") == [{"accession_number": "0000908834-26-000540", "n": 118}]
    assert session.get.call_count == 1, "only the amendment needs its cover page"
    assert storage.get_filings_missing_metadata() == []


def test_metadata_failure_never_fails_the_cycle(caplog):
    storage = MagicMock()
    storage.get_filings_missing_metadata.side_effect = RuntimeError("locked")
    with caplog.at_level(logging.WARNING):
        _processor(storage)._fill_missing_metadata()
    assert "locked" in caplog.text


def test_backfill_stops_when_sec_keeps_refusing(tmp_path):
    storage = MagicMock()
    storage.get_filings_missing_metadata.return_value = [
        {"accession_number": f"0000000001-26-{i:06d}", "fund_cik": "1"} for i in range(50)
    ]
    session = MagicMock()
    session.get.return_value = MagicMock(status_code=403)

    summary = run_backfill(
        storage, session=session, user_agent="x", catalog_path=tmp_path / "none.json",
        rate_limiter=MagicMock(), stop_after_failures=3, out=lambda _line: None,
    )

    assert session.get.call_count == 3
    assert summary.failed == 3
