"""Owner login for the production copy (src/api/owner_login.py)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api import owner_login
from src.api.app import create_app

OWNER = "owner@example.com"
PASSWORD = "correct horse"
# Made with Werkzeug's generate_password_hash, the same format SearchForAlpha uses.
SCRYPT_HASH = (
    "scrypt:32768:8:1$MHpG9s181eWIN36p$622b152e2da2104be5228a3c694ebd2b10187e5d36b65aa059625edd083942e9"
    "e82d4a6f92e5d2fcd3e25ca985fbfb1e5b56aa171552ee077340fc99d34420d1"
)
PBKDF2_HASH = "pbkdf2:sha256:1000$CVLZCIuwHKRJX7OS$b60e9c4342af9450580c162cfaf162fe97945c1a4d391e83647dcc6a88be4a9b"
SECRET = "x" * 40


@pytest.fixture
def login_env(monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.setenv("F8_LOGIN_REQUIRED", "1")
    monkeypatch.setenv("SITE_LOGIN_EMAIL", OWNER)
    monkeypatch.setenv("SITE_LOGIN_PASSWORD_HASH", PBKDF2_HASH)
    monkeypatch.setenv("SITE_SECRET_KEY", SECRET)


@pytest.fixture
def client(login_env):
    with TestClient(create_app(), follow_redirects=False) as c:
        yield c


def _sign_in(client: TestClient, email: str = OWNER, password: str = PASSWORD, next_: str = "/"):
    return client.post("/login", data={"email": email, "password": password, "next": next_})


@pytest.mark.parametrize("stored", [SCRYPT_HASH, PBKDF2_HASH])
def test_werkzeug_hashes_verify(stored):
    assert owner_login.check_password_hash(stored, PASSWORD)
    assert not owner_login.check_password_hash(stored, "wrong")


def test_malformed_hash_never_verifies():
    assert not owner_login.check_password_hash("plain-text", PASSWORD)
    assert not owner_login.check_password_hash("md5$x$y", PASSWORD)


def test_signed_out_api_is_401_and_pages_redirect_to_login(client):
    assert client.get("/api/funds").status_code == 401
    assert client.get("/api/session").status_code == 401
    page = client.get("/fund-analysis?fund=X")
    assert page.status_code == 303
    assert page.headers["location"].startswith("/login?next=/fund-analysis")


def test_health_and_login_form_stay_open(client):
    assert client.get("/api/health").status_code == 200
    assert "Sign in" in client.get("/login").text


def test_owner_signs_in_and_reaches_the_api(client):
    response = _sign_in(client, email="Owner@Example.com", next_="/holdings-search?q=AAPL")
    assert response.status_code == 303
    assert response.headers["location"] == "/holdings-search?q=AAPL"
    assert client.get("/api/session").json() == {"login_required": True, "authenticated": True}


def test_wrong_password_or_other_email_is_refused(client):
    assert _sign_in(client, password="nope").status_code == 401
    assert _sign_in(client, email="someone@example.com").status_code == 401
    assert client.get("/api/session").status_code == 401


def test_offsite_next_is_ignored(client):
    assert _sign_in(client, next_="//evil.example/x").headers["location"] == "/"


def test_five_failures_lock_the_form(client):
    for _ in range(owner_login.MAX_FAILURES):
        _sign_in(client, password="nope")
    assert _sign_in(client).status_code == 401  # right password, still locked


def test_logout_clears_the_cookie(client):
    _sign_in(client)
    client.get("/logout")
    assert client.get("/api/session").status_code == 401


def test_password_change_signs_old_cookies_out(login_env, monkeypatch):
    login = owner_login.OwnerLogin.from_env()
    token = login.mint()
    assert login.verify(token) == OWNER
    monkeypatch.setenv("SITE_LOGIN_PASSWORD_HASH", SCRYPT_HASH)
    assert owner_login.OwnerLogin.from_env().verify(token) is None


def test_tampered_or_expired_cookie_is_refused(login_env):
    login = owner_login.OwnerLogin.from_env()
    token = login.mint(now=1_000)
    assert login.verify(token, now=1_000 + owner_login.SESSION_SECONDS + 1) is None
    assert login.verify(token[:-1] + ("0" if token[-1] != "0" else "1"), now=1_000) is None


@pytest.mark.parametrize("unset", ["SITE_LOGIN_EMAIL", "SITE_LOGIN_PASSWORD_HASH", "SITE_SECRET_KEY"])
def test_required_without_config_refuses_to_start(login_env, monkeypatch, unset):
    monkeypatch.delenv(unset)
    with pytest.raises(owner_login.LoginConfigError):
        create_app()


def test_short_secret_refuses_to_start(login_env, monkeypatch):
    monkeypatch.setenv("SITE_SECRET_KEY", "short")
    with pytest.raises(owner_login.LoginConfigError):
        create_app()


def test_cannot_combine_with_demo_mode(login_env, monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "1")
    with pytest.raises(owner_login.LoginConfigError):
        create_app()


def test_login_off_is_local_development(monkeypatch):
    monkeypatch.delenv("DEMO_MODE", raising=False)
    monkeypatch.delenv("F8_LOGIN_REQUIRED", raising=False)
    with TestClient(create_app()) as client:
        assert client.get("/api/session").json() == {"login_required": False, "authenticated": True}
