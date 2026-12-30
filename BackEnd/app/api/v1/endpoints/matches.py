import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status

from app.schemas.matches import MatchesResponseSchema
from app.services.matches_aggregator import (
    MATCH_DATA_ATTRIBUTION,
    MatchProviderError,
    MatchesRateLimitError,
    MatchesUnavailableError,
    matches_service,
    tunis_today,
    validate_calendar_range,
    validate_date_str,
)

logger = logging.getLogger("api.matches")

router = APIRouter()


def _handle_service_error(err: Exception) -> None:
    if isinstance(err, MatchesUnavailableError):
        logger.warning("Matches service unavailable: %s", err)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(err))
    if isinstance(err, MatchesRateLimitError):
        logger.warning("Matches provider rate limited: %s", err)
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(err))
    if isinstance(err, MatchProviderError):
        logger.error("Matches provider error: %s", err)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(err))
    logger.exception("Unexpected error in matches endpoint")
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Unexpected error retrieving match data.",
    )


@router.get(
    "/today",
    response_model=MatchesResponseSchema,
    summary="Get today's matches (Africa/Tunis)",
    description=(
        "Return real fixtures for a given date (default: today in Africa/Tunis). "
        "Uses 5DollarFootballAPI first, then configured fallback providers. "
        "Fixtures are cached for 10 minutes."
    ),
)
async def get_today_matches(
    date: Optional[str] = Query(
        None,
        description="Date in YYYY-MM-DD format (Africa/Tunis). Defaults to today.",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
    ),
):
    day = date or tunis_today()
    try:
        validate_date_str(day)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date. Expected a real calendar date in YYYY-MM-DD format.",
        )

    try:
        result = await matches_service.get_today(day)
    except HTTPException:
        raise
    except Exception as err:
        _handle_service_error(err)

    return {
        "timezone": result.get("timezone", "Africa/Tunis"),
        "date": day,
        "count": result.get("count", 0),
        "provider": result.get("provider"),
        "stale": result.get("stale", False),
        "stale_reason": result.get("stale_reason"),
        "attribution": MATCH_DATA_ATTRIBUTION,
        "matches": result.get("matches", []),
    }


@router.get(
    "/live",
    response_model=MatchesResponseSchema,
    summary="Get live matches right now",
    description=(
        "Return only in-play matches from the configured provider. "
        "Live responses are cached for 60 seconds. Missing keys or rate limits "
        "return an honest error instead of invented matches."
    ),
)
async def get_live_matches():
    try:
        result = await matches_service.get_live()
    except HTTPException:
        raise
    except Exception as err:
        _handle_service_error(err)

    return {
        "timezone": result.get("timezone", "Africa/Tunis"),
        "count": result.get("count", 0),
        "provider": result.get("provider"),
        "stale": result.get("stale", False),
        "stale_reason": result.get("stale_reason"),
        "attribution": MATCH_DATA_ATTRIBUTION,
        "matches": result.get("matches", []),
    }


@router.get(
    "/calendar",
    response_model=MatchesResponseSchema,
    summary="Get match calendar for a date range (max 7 days)",
    description=(
        "Return matches between from and to inclusive (YYYY-MM-DD, Africa/Tunis). "
        "Range is limited to at most 7 days. Cached for 10 minutes."
    ),
)
async def get_calendar_matches(
    from_date: str = Query(
        ...,
        alias="from",
        description="Start date YYYY-MM-DD",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
    ),
    to_date: str = Query(
        ...,
        alias="to",
        description="End date YYYY-MM-DD (max 7 days inclusive)",
        pattern=r"^\d{4}-\d{2}-\d{2}$",
    ),
):
    try:
        validate_calendar_range(from_date, to_date)
    except ValueError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err))

    try:
        result = await matches_service.get_calendar(from_date, to_date)
    except HTTPException:
        raise
    except Exception as err:
        _handle_service_error(err)

    return {
        "timezone": result.get("timezone", "Africa/Tunis"),
        "from_": from_date,
        "to": to_date,
        "count": result.get("count", 0),
        "provider": result.get("provider"),
        "stale": result.get("stale", False),
        "stale_reason": result.get("stale_reason"),
        "attribution": MATCH_DATA_ATTRIBUTION,
        "matches": result.get("matches", []),
    }
