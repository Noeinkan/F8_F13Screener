"""Owner login: the full dashboard behind one email + password.

The production copy (13f.noeinsolutions.com) is the owner's alone. With
``F8_LOGIN_REQUIRED=1`` every request -- pages and API alike -- needs a signed
cookie, minted by the server-rendered form at ``/login``. Same credentials as
SearchForAlpha's hosted workspace:

- ``SITE_LOGIN_EMAIL`` -- the one address that may sign in;
- ``SITE_LOGIN_PASSWORD_HASH`` -- a Werkzeug hash (``scrypt:…`` or
  ``pbkdf2:…``), so the plain password never reaches the server and the same
  hash works on both sites. Make one with
  ``python -c "from werkzeug.security import generate_password_hash as g; print(g(input()))"``;
- ``SITE_SECRET_KEY`` -- at least 32 characters, signs the cookie.

Fail closed: with the flag on and any of the three missing or malformed, the
API refuses to start. Off (the default) is local development on the owner's
machine, unchanged. It cannot be combined with ``DEMO_MODE``, which has its own
gate.

The cookie carries the email, an expiry and a fingerprint of the password hash,
so changing the password signs every browser out. Five wrong tries from one IP
lock the form for fifteen minutes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import html
import os
import threading
import time
from urllib.parse import parse_qs, quote

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from src.api.service_token import SERVICE_SEARCH_PATH

COOKIE_NAME = "f8_session"
SESSION_SECONDS = 14 * 24 * 3600
MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60
MIN_SECRET_KEY_LENGTH = 32
# SERVICE_SEARCH_PATH is open to this gate only: its route demands the service token.
OPEN_PATHS = frozenset({"/login", "/logout", "/api/health", "/robots.txt", SERVICE_SEARCH_PATH})


class LoginConfigError(RuntimeError):
    """The login cannot work, so the dashboard must not start."""


def is_required() -> bool:
    return (os.getenv("F8_LOGIN_REQUIRED") or "").strip().lower() in {"1", "true", "yes", "on"}


# ------------------------------------------------------------ password hash --
def check_password_hash(stored: str, password: str) -> bool:
    """Verify ``password`` against a Werkzeug ``scrypt:`` or ``pbkdf2:`` hash."""
    try:
        method, salt, expected = stored.split("$", 2)
        parts = method.split(":")
        secret, salt_bytes = password.encode("utf-8"), salt.encode("utf-8")
        if parts[0] == "scrypt":
            n, r, p = (int(x) for x in parts[1:4]) if len(parts) == 4 else (2**15, 8, 1)
            actual = hashlib.scrypt(secret, salt=salt_bytes, n=n, r=r, p=p, maxmem=132 * n * r * p).hex()
        elif parts[0] == "pbkdf2":
            name = parts[1] if len(parts) > 1 else "sha256"
            iterations = int(parts[2]) if len(parts) > 2 else 1_000_000
            actual = hashlib.pbkdf2_hmac(name, secret, salt_bytes, iterations).hex()
        else:
            return False
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


class OwnerLogin:
    def __init__(self, email: str, password_hash: str, secret_key: str) -> None:
        self.email = email.strip().lower()
        self.password_hash = password_hash
        self._key = hashlib.sha256(("f8-owner/" + secret_key).encode("utf-8")).digest()
        self._fingerprint = hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> "OwnerLogin":
        email = (os.getenv("SITE_LOGIN_EMAIL") or "").strip().lower()
        password_hash = (os.getenv("SITE_LOGIN_PASSWORD_HASH") or "").strip()
        secret_key = (os.getenv("SITE_SECRET_KEY") or "").strip()
        missing = [name for name, value in (
            ("SITE_LOGIN_EMAIL", email),
            ("SITE_LOGIN_PASSWORD_HASH", password_hash),
            ("SITE_SECRET_KEY", secret_key),
        ) if not value]
        if missing:
            raise LoginConfigError(f"F8_LOGIN_REQUIRED is on but {', '.join(missing)} unset")
        if not password_hash.startswith(("scrypt:", "pbkdf2:")) or password_hash.count("$") != 2:
            raise LoginConfigError("SITE_LOGIN_PASSWORD_HASH is not a Werkzeug hash (scrypt:... or pbkdf2:...)")
        if len(secret_key) < MIN_SECRET_KEY_LENGTH:
            raise LoginConfigError(f"SITE_SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters")
        return cls(email, password_hash, secret_key)

    # ------------------------------------------------------------ cookie --
    def _sign(self, payload: str) -> str:
        return hmac.new(self._key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def mint(self, now: float | None = None) -> str:
        expires = int((now or time.time()) + SESSION_SECONDS)
        payload = f"{self.email}|{expires}|{self._fingerprint}"
        encoded = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")
        return f"{encoded}.{self._sign(payload)}"

    def verify(self, token: str | None, now: float | None = None) -> str | None:
        """The signed-in email, or None."""
        if not token or "." not in token:
            return None
        encoded, signature = token.rsplit(".", 1)
        try:
            payload = base64.urlsafe_b64decode(encoded.encode("ascii")).decode("utf-8")
            email, expires, mark = payload.split("|")
        except (ValueError, UnicodeDecodeError):
            return None
        if not hmac.compare_digest(self._sign(payload), signature):
            return None
        if int(expires) < (now or time.time()) or mark != self._fingerprint or email != self.email:
            return None
        return email

    # ----------------------------------------------------------- lockout --
    def _recent(self, ip: str, now: float) -> list[float]:
        recent = [t for t in self._failures.get(ip, []) if now - t < LOCK_SECONDS]
        if recent:
            self._failures[ip] = recent
        else:
            self._failures.pop(ip, None)
        return recent

    def locked(self, ip: str) -> bool:
        with self._lock:
            return len(self._recent(ip, time.monotonic())) >= MAX_FAILURES

    def check(self, ip: str, email: str, password: str) -> bool:
        with self._lock:
            now = time.monotonic()
            if len(self._recent(ip, now)) >= MAX_FAILURES:
                return False
            ok = hmac.compare_digest(email.strip().lower(), self.email) and check_password_hash(
                self.password_hash, password)
            if ok:
                self._failures.pop(ip, None)
            else:
                self._failures.setdefault(ip, []).append(now)
            return ok


def _client_ip(request: Request) -> str:
    # nginx (the only way in) sets X-Real-IP; the container publishes no port.
    return request.headers.get("x-real-ip") or (request.client.host if request.client else "?")


def _safe_next(target: str) -> str:
    # Same-site paths only: "//evil.com" and "/\\evil.com" are other hosts to a browser.
    if not target.startswith("/") or target.startswith(("//", "/\\")) or target.startswith("/login"):
        return "/"
    return target


def install(app: FastAPI) -> OwnerLogin:
    """Put the login in front of every route. Raises LoginConfigError if unusable."""
    login = OwnerLogin.from_env()

    @app.middleware("http")
    async def owner_gate(request: Request, call_next):
        path = request.url.path
        if path in OPEN_PATHS or login.verify(request.cookies.get(COOKIE_NAME)):
            return await call_next(request)
        if path.startswith("/api/") or request.method != "GET":
            return JSONResponse(status_code=401, content={"detail": {
                "code": "login_required", "message": "Signed out. Reload the page to sign in."}})
        target = path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(_safe_next(target), safe="/?=&"), status_code=303)

    @app.get("/login", include_in_schema=False)
    async def login_form(request: Request, next: str = "/") -> Response:
        return _page(_safe_next(next), locked=login.locked(_client_ip(request)))

    @app.post("/login", include_in_schema=False)
    async def login_submit(request: Request) -> Response:
        # A plain urlencoded form: parsed here so the login needs no python-multipart.
        fields = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
        form = {key: values[0] for key, values in fields.items() if values}
        target = _safe_next(form.get("next") or "/")
        ip = _client_ip(request)
        if not login.check(ip, form.get("email", ""), form.get("password", "")):
            return _page(target, error=True, locked=login.locked(ip), status_code=401)
        response = RedirectResponse(target, status_code=303)
        response.set_cookie(
            COOKIE_NAME, login.mint(), max_age=SESSION_SECONDS, httponly=True,
            secure=request.headers.get("x-forwarded-proto") == "https", samesite="lax", path="/",
        )
        return response

    @app.get("/logout", include_in_schema=False)
    async def logout() -> Response:
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(COOKIE_NAME, path="/")
        return response

    @app.get("/api/session", include_in_schema=False)
    async def session() -> dict:
        # Reached only through the gate, so whoever gets an answer is the owner.
        return {"login_required": True, "authenticated": True}

    return login


def install_open_session(app: FastAPI) -> None:
    """``/api/session`` with the login off: local development, the owner's machine."""

    @app.get("/api/session", include_in_schema=False)
    async def session() -> dict:
        return {"login_required": False, "authenticated": True}


def _page(target: str, error: bool = False, locked: bool = False, status_code: int = 200) -> HTMLResponse:
    if locked:
        message = '<p class="err">Too many wrong tries. Wait 15 minutes and try again.</p>'
    elif error:
        message = '<p class="err">Wrong email or password.</p>'
    else:
        message = ""
    body = _LOGIN_HTML.replace("{{message}}", message).replace("{{next}}", html.escape(target, quote=True))
    return HTMLResponse(body, status_code=status_code, headers={"Cache-Control": "no-store"})


_LOGIN_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>13F Screener — sign in</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #f4f6fa; color: #1b2a41; font: 15px/1.5 system-ui, sans-serif; }
  form { width: min(340px, calc(100vw - 32px)); padding: 28px; border: 1px solid #d5dbe5;
         border-radius: 8px; background: #fff; }
  h1 { margin: 0 0 4px; font-size: 18px; color: #1b2a41; }
  p.sub { margin: 0 0 20px; color: #5b6b82; font-size: 13px; }
  label { display: block; margin: 12px 0 4px; font-size: 13px; color: #5b6b82; }
  input { box-sizing: border-box; width: 100%; padding: 9px 10px; border: 1px solid #c4ccd8;
          border-radius: 4px; font: inherit; }
  button { margin-top: 20px; width: 100%; padding: 10px; border: 0; border-radius: 4px;
           background: #1b2a41; color: #fff; font: 600 15px system-ui, sans-serif; cursor: pointer; }
  .err { margin: 12px 0 0; color: #c0392b; font-size: 13px; }
</style></head>
<body><form method="post" action="/login">
  <h1>13F Screener</h1>
  <p class="sub">Private dashboard — sign in</p>
  <input type="hidden" name="next" value="{{next}}">
  <label for="email">Email</label>
  <input id="email" name="email" type="email" autocomplete="username" required autofocus>
  <label for="password">Password</label>
  <input id="password" name="password" type="password" autocomplete="current-password" required>
  {{message}}
  <button type="submit">Sign in</button>
</form></body></html>
"""
