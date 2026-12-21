"""Read-only service token: one address for the Noein Agents bot (NOI-115 G10).

The live site's lock is the nginx password, which a bot sending
``Authorization: Bearer`` cannot answer. nginx therefore leaves exactly one
address, :data:`SERVICE_SEARCH_PATH`, out of that password, and this module is
the lock there instead. ``/api/holdings/search`` stays behind the password: the
search page calls it, and a browser has no token to send.

``F8_SERVICE_TOKEN`` holds the token (32+ characters). Unset means closed: every
request is refused, never let through. Keep :data:`SERVICE_SEARCH_PATH` equal to
the ``location =`` line in ``deploy/edge/f8-live.conf``; a test compares them.
"""

from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, Request

SERVICE_SEARCH_PATH = "/api/service/holdings/search"
MIN_LENGTH = 32


class ServiceTokenError(RuntimeError):
    """The configured token is too short to be safe on a public address."""


def _configured() -> str:
    return (os.getenv("F8_SERVICE_TOKEN") or "").strip()


def validate() -> None:
    """Refuse to start with a token short enough to guess. Unset is fine: closed."""
    configured = _configured()
    if configured and len(configured) < MIN_LENGTH:
        raise ServiceTokenError(f"F8_SERVICE_TOKEN must be at least {MIN_LENGTH} characters")


def require(request: Request) -> None:
    """FastAPI dependency: 401 unless the request carries the configured token.

    The answer is the same whether the token is missing, wrong or not configured,
    so a stranger learns nothing about the server from it.
    """
    expected = _configured()
    scheme, _, presented = request.headers.get("authorization", "").partition(" ")
    if (
        expected
        and scheme.lower() == "bearer"
        and hmac.compare_digest(presented.strip().encode("utf-8"), expected.encode("utf-8"))
    ):
        return
    raise HTTPException(
        status_code=401,
        detail={"code": "service_token_required", "message": "A valid service token is required."},
        headers={"WWW-Authenticate": "Bearer"},
    )
