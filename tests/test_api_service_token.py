"""The bot's address: a token opens it, and it opens nothing else (NOI-115 G10)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import owner_login, service_token
from src.api.app import create_app
from src.api.routers import holdings

PATH = service_token.SERVICE_SEARCH_PATH
PAGE_PATH = "/api/holdings/search"
GOOD = "t" * 40
VHOST = Path(__file__).resolve().parents[1] / "deploy" / "edge" / "f8-live.conf"


@pytest.fixture(autouse=True)
def fixed_search(monkeypatch):
    for name in ("DEMO_MODE", "F8_LOGIN_REQUIRED", "F8_SERVICE_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(holdings, "_search_holdings", lambda q, limit: {"query": q, "limit": limit})


def _client() -> TestClient:
    # Not entered as a context manager: startup would touch the real database.
    return TestClient(create_app(), follow_redirects=False)


def _bearer(value: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {value}"}


def test_right_token_gets_the_same_answer_as_the_page(monkeypatch):
    monkeypatch.setenv("F8_SERVICE_TOKEN", GOOD)
    client = _client()
    bot = client.get(PATH, params={"q": "BRK-B", "limit": 7}, headers=_bearer(GOOD))
    page = client.get(PAGE_PATH, params={"q": "BRK-B", "limit": 7})
    assert bot.status_code == page.status_code == 200
    assert bot.json() == page.json() == {"query": "BRK-B", "limit": 7}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        _bearer("w" * 40),
        _bearer(GOOD[:-1]),
        _bearer(""),
        {"Authorization": GOOD},
        {"Authorization": f"Basic {GOOD}"},
    ],
    ids=["missing", "wrong", "truncated", "empty", "no-scheme", "basic"],
)
def test_missing_or_wrong_token_is_refused(monkeypatch, headers):
    monkeypatch.setenv("F8_SERVICE_TOKEN", GOOD)
    response = _client().get(PATH, params={"q": "AAPL"}, headers=headers)
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "service_token_required"


@pytest.mark.parametrize("configured", [None, "", "   "])
@pytest.mark.parametrize("headers", [{}, _bearer(""), _bearer(GOOD)], ids=["none", "empty", "some"])
def test_no_token_configured_refuses_everyone(monkeypatch, configured, headers):
    if configured is not None:
        monkeypatch.setenv("F8_SERVICE_TOKEN", configured)
    assert _client().get(PATH, params={"q": "AAPL"}, headers=headers).status_code == 401


def test_token_is_checked_before_the_query(monkeypatch):
    monkeypatch.setenv("F8_SERVICE_TOKEN", GOOD)
    client = _client()
    assert client.get(PATH).status_code == 401
    assert client.get(PATH, headers=_bearer(GOOD)).status_code == 422


def test_read_only(monkeypatch):
    monkeypatch.setenv("F8_SERVICE_TOKEN", GOOD)
    assert _client().post(PATH, params={"q": "AAPL"}, headers=_bearer(GOOD)).status_code == 405


def test_short_token_stops_the_api_from_starting(monkeypatch):
    monkeypatch.setenv("F8_SERVICE_TOKEN", "short")
    with pytest.raises(service_token.ServiceTokenError):
        create_app()


def test_with_the_owner_login_on_the_token_opens_only_its_address(monkeypatch):
    from tests.test_owner_login import OWNER, PBKDF2_HASH, SECRET

    monkeypatch.setenv("F8_SERVICE_TOKEN", GOOD)
    monkeypatch.setenv("F8_LOGIN_REQUIRED", "1")
    monkeypatch.setenv("SITE_LOGIN_EMAIL", OWNER)
    monkeypatch.setenv("SITE_LOGIN_PASSWORD_HASH", PBKDF2_HASH)
    monkeypatch.setenv("SITE_SECRET_KEY", SECRET)
    client = _client()
    assert client.get(PATH, params={"q": "AAPL"}, headers=_bearer(GOOD)).status_code == 200
    assert client.get(PATH, params={"q": "AAPL"}).status_code == 401
    for closed in (PAGE_PATH, "/api/funds", PATH + "/export"):
        refused = client.get(closed, params={"q": "AAPL"}, headers=_bearer(GOOD))
        assert refused.status_code == 401
        assert refused.json()["detail"]["code"] == "login_required"
    assert PATH in owner_login.OPEN_PATHS


def test_nginx_leaves_only_this_address_out_of_the_password():
    text = re.sub(r"#.*", "", VHOST.read_text(encoding="utf-8"))
    https = text[text.index("listen 443"):]
    blocks = re.findall(r"location\s+([^{]+?)\s*\{([^}]*)\}", https)
    without_password = [target for target, body in blocks if re.search(r"auth_basic\s+off", body)]
    assert without_password == [f"= {PATH}"]
    # The whole server asks for the password; only a location may switch it off.
    assert len(re.findall(r"auth_basic\s+off", https)) == 1
    assert re.search(r'auth_basic\s+"', https)
    # Fixed upstream path: nginx otherwise forwards the address as typed, and
    # "/api/funds/../service/..." would reach F8 without having been checked.
    body = dict(blocks)[f"= {PATH}"]
    assert re.search(rf"proxy_pass\s+http://host\.docker\.internal:5173{re.escape(PATH)};", body)
