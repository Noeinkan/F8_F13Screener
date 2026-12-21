"""The Noein Agents bot's read-only address: the holdings search behind a token."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from src.api import service_token
from src.api.routers import holdings
from src.web.pages.holdings_search import MAX_SEARCH_DISPLAY_ROWS

router = APIRouter(tags=["service"])


@router.get(service_token.SERVICE_SEARCH_PATH, dependencies=[Depends(service_token.require)])
def service_holdings_search(
    q: str = Query(min_length=1),
    limit: int = Query(default=MAX_SEARCH_DISPLAY_ROWS, ge=1, le=MAX_SEARCH_DISPLAY_ROWS),
) -> dict[str, object]:
    """The same answer as ``GET /api/holdings/search``, by calling it."""
    return holdings.holdings_search(q=q, limit=limit)
