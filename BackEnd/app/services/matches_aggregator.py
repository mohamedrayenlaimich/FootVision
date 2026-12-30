import asyncio
import logging
import re
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings
from app.services.api_football.client import (
    APIFootballAuthError,
    APIFootballRateLimitError,
)
from app.services.api_football.fixtures import APIFootballFixtureService
from app.services.five_dollar_football.client import FiveDollarRateLimitError
from app.services.five_dollar_football.fixtures import FiveDollarFixtureService
from app.services.football_data.client import (
    FootballDataAuthError,
    FootballDataRateLimitError,
)
from app.services.football_data.matches import FootballMatchService
from app.services.highlightly.client import HighlightlyRateLimitError
from app.services.highlightly.fixtures import HighlightlyFixtureService
from app.services.sportmonks.calendar import sportmonks_calendar_service

logger = logging.getLogger("matches.aggregator")

try:
    TUNIS_TZ = ZoneInfo("Africa/Tunis")
except ZoneInfoNotFoundError:
    # Windows without tzdata: Tunisia is fixed UTC+1 (no DST since 2008).
    TUNIS_TZ = timezone(timedelta(hours=1), name="Africa/Tunis")
LIVE_CACHE_TTL_SECONDS = 60
FIXTURES_CACHE_TTL_SECONDS = 600
STALE_CACHE_TTL_SECONDS = 3600
MAX_CALENDAR_DAYS = 7
MATCH_DATA_ATTRIBUTION = "Football data by 5DollarFootballAPI"

_AGGREGATE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

_PLACEHOLDER_KEYS = {
    "",
    "your_api_key_here",
    "your_api_football_key_here",
    "your_sportmonks_token_here",
    "your_five_dollar_football_api_key_here",
    "your_highlightly_api_key_here",
    "fb_live_your_key",
    "YOUR_API_KEY",
}

_API_FOOTBALL_LIVE = {"1H", "HT", "2H", "ET", "BT", "P", "INT", "LIVE"}
_API_FOOTBALL_FINISHED = {"FT", "AET", "PEN"}
_API_FOOTBALL_NOT_STARTED = {"NS", "TBD"}

_FOOTBALL_DATA_FINISHED = {"FINISHED", "AWARDED"}
_FOOTBALL_DATA_LIVE = {"IN_PLAY", "PAUSED"}

_HIGHLIGHTLY_LIVE = {
    "first half",
    "half time",
    "second half",
    "extra time",
    "break time",
    "penalties",
    "in progress",
}
_HIGHLIGHTLY_FINISHED = {
    "finished",
    "finished after penalties",
    "finished after extra time",
    "awarded",
}


class MatchesServiceError(Exception):
    pass


class MatchesUnavailableError(MatchesServiceError):
    pass


class MatchesRateLimitError(MatchesServiceError):
    pass


class MatchProviderError(MatchesServiceError):
    pass


def clear_matches_cache() -> None:
    _AGGREGATE_CACHE.clear()


def tunis_today() -> str:
    return datetime.now(TUNIS_TZ).date().isoformat()


def _parse_kickoff(raw: str) -> Optional[datetime]:
    if not raw:
        return None
    value = raw.strip()
    try:
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def _kickoff_fields(raw: str) -> Tuple[str, str, str]:
    parsed = _parse_kickoff(raw)
    if parsed is None:
        return raw, raw[:10], raw[11:16] if len(raw) >= 16 else ""
    tunis = parsed.astimezone(TUNIS_TZ)
    return parsed.isoformat().replace("+00:00", "Z"), tunis.date().isoformat(), tunis.strftime("%H:%M")


def _key_configured(value: Optional[str]) -> bool:
    return bool(value) and value.strip() not in _PLACEHOLDER_KEYS


def _configured_providers() -> List[str]:
    providers: List[str] = []
    if _key_configured(settings.FIVE_DOLLAR_FOOTBALL_API_KEY):
        providers.append("5dollarfootball")
    if _key_configured(settings.HIGHLIGHTLY_API_KEY):
        providers.append("highlightly")
    if _key_configured(settings.FOOTBALL_DATA_API_KEY):
        providers.append("football-data")
    if _key_configured(settings.SPORTMONKS_API_TOKEN):
        providers.append("sportmonks")
    if _key_configured(settings.API_FOOTBALL_KEY):
        providers.append("api-football")
    return providers


def _api_football_status_label(short: str) -> str:
    code = (short or "").upper()
    if code in _API_FOOTBALL_FINISHED:
        return "FT"
    if code in _API_FOOTBALL_LIVE:
        return "LIVE"
    if code in _API_FOOTBALL_NOT_STARTED:
        return "NS"
    return code or "NS"


def _football_data_status_label(status_raw: str) -> str:
    code = (status_raw or "").upper()
    if code in _FOOTBALL_DATA_FINISHED:
        return "FT"
    if code in _FOOTBALL_DATA_LIVE:
        return "LIVE"
    if code in {"SCHEDULED", "TIMED"}:
        return "NS"
    if code == "POSTPONED":
        return "PST"
    if code == "SUSPENDED":
        return "SUSP"
    if code == "CANCELLED":
        return "CANC"
    return code or "NS"


def _five_dollar_status_label(status_raw: str) -> str:
    code = (status_raw or "").strip().lower()
    if code == "in_play":
        return "LIVE"
    if code == "finished":
        return "FT"
    if code == "scheduled":
        return "NS"
    if code == "unknown":
        return "UNKNOWN"
    return code.upper() if code else "NS"


def _five_dollar_minute(item: Dict[str, Any], label: str) -> Optional[int]:
    if label != "LIVE":
        return None
    code = item.get("status_code")
    if isinstance(code, bool):
        return None
    if isinstance(code, int):
        return code
    if isinstance(code, str):
        text = code.strip().lower()
        if text == "half":
            return 45
        if text.isdigit():
            return int(text)
    return None


def _highlightly_status_label(description: str) -> str:
    code = (description or "").strip().lower()
    if code in _HIGHLIGHTLY_LIVE:
        return "LIVE"
    if code in _HIGHLIGHTLY_FINISHED:
        return "FT"
    if code in {"not started", "to be announced"}:
        return "NS"
    if code == "postponed":
        return "PST"
    if code == "cancelled":
        return "CANC"
    if code == "abandoned":
        return "ABD"
    if code == "suspended":
        return "SUSP"
    if code == "interrupted":
        return "INT"
    if not code:
        return "NS"
    return "UNKNOWN"


def _highlightly_minute(state: Dict[str, Any], label: str) -> Optional[int]:
    if label != "LIVE":
        return None
    clock = state.get("clock")
    if isinstance(clock, bool):
        return None
    if isinstance(clock, int):
        return clock
    if isinstance(clock, float):
        return int(clock)
    if isinstance(clock, str) and clock.strip().isdigit():
        return int(clock.strip())
    return None


def _parse_highlightly_score(state: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
    score = state.get("score") or {}
    if not isinstance(score, dict):
        return None, None
    current = score.get("current")
    if not isinstance(current, str):
        return None, None
    match = re.match(r"^\s*(\d+)\s*[-:]\s*(\d+)\s*$", current)
    if not match:
        return None, None
    return int(match.group(1)), int(match.group(2))


def _normalize_five_dollar(item: Dict[str, Any]) -> Dict[str, Any]:
    league = item.get("league") or {}
    teams = item.get("teams") or {}
    home = teams.get("home") or {}
    away = teams.get("away") or {}
    goals = item.get("goals") or {}
    status_raw = str(item.get("status") or "")
    label = _five_dollar_status_label(status_raw)
    minute = _five_dollar_minute(item, label)

    kickoff_raw = item.get("kickoff_utc") or ""
    if not kickoff_raw and item.get("kickoff_ts") is not None:
        try:
            kickoff_raw = datetime.fromtimestamp(
                int(item["kickoff_ts"]), tz=timezone.utc
            ).isoformat()
        except (TypeError, ValueError, OverflowError):
            kickoff_raw = ""
    kickoff, match_date, kickoff_tunis = _kickoff_fields(str(kickoff_raw))

    round_raw = item.get("round")
    round_text = str(round_raw) if round_raw not in (None, "") else None

    return {
        "id": item.get("id"),
        "provider": "5dollarfootball",
        "kickoff": kickoff,
        "kickoff_tunis": kickoff_tunis,
        "match_date": match_date,
        "status": status_raw or label,
        "status_label": label,
        "minute": minute,
        "league": {
            "id": league.get("id"),
            "name": league.get("name") or "Unknown League",
            "logo": None,
            "round": round_text,
        },
        "home_team": {
            "id": home.get("id"),
            "name": home.get("name") or "Home Team",
            "logo": None,
        },
        "away_team": {
            "id": away.get("id"),
            "name": away.get("name") or "Away Team",
            "logo": None,
        },
        "score": {
            "home": goals.get("home"),
            "away": goals.get("away"),
        },
    }


def _normalize_highlightly(item: Dict[str, Any]) -> Dict[str, Any]:
    league = item.get("league") or {}
    home = item.get("homeTeam") or {}
    away = item.get("awayTeam") or {}
    state = item.get("state") or {}
    description = str(state.get("description") or "")
    label = _highlightly_status_label(description)
    minute = _highlightly_minute(state, label)
    home_score, away_score = _parse_highlightly_score(state)
    kickoff, match_date, kickoff_tunis = _kickoff_fields(str(item.get("date") or ""))
    round_raw = item.get("round")
    round_text = str(round_raw) if round_raw not in (None, "") else None

    return {
        "id": item.get("id"),
        "provider": "highlightly",
        "kickoff": kickoff,
        "kickoff_tunis": kickoff_tunis,
        "match_date": match_date,
        "status": description or label,
        "status_label": label,
        "minute": minute,
        "league": {
            "id": league.get("id"),
            "name": league.get("name") or "Unknown League",
            "logo": league.get("logo"),
            "round": round_text,
        },
        "home_team": {
            "id": home.get("id"),
            "name": home.get("name") or "Home Team",
            "logo": home.get("logo"),
        },
        "away_team": {
            "id": away.get("id"),
            "name": away.get("name") or "Away Team",
            "logo": away.get("logo"),
        },
        "score": {
            "home": home_score,
            "away": away_score,
        },
    }


def _normalize_api_football(item: Dict[str, Any]) -> Dict[str, Any]:
    """
    Normalize a fixture already shaped by APIFootballFixtureService._normalize_fixtures
    (fixture_id, date, status, league, home_team, away_team, goals).
    """
    league = item.get("league") or {}
    home = item.get("home_team") or {}
    away = item.get("away_team") or {}
    goals = item.get("goals") or {}
    status = item.get("status") or {}
    short = status.get("short") or ""
    label = _api_football_status_label(short)
    kickoff, match_date, kickoff_tunis = _kickoff_fields(item.get("date") or "")

    elapsed = status.get("elapsed")
    minute = elapsed if label == "LIVE" and isinstance(elapsed, int) else None

    return {
        "id": item.get("fixture_id"),
        "provider": "api-football",
        "kickoff": kickoff,
        "kickoff_tunis": kickoff_tunis,
        "match_date": match_date,
        "status": short or label,
        "status_label": label,
        "minute": minute,
        "league": {
            "id": league.get("id"),
            "name": league.get("name") or "Unknown League",
            "logo": league.get("logo"),
            "round": league.get("round"),
        },
        "home_team": {
            "id": home.get("id"),
            "name": home.get("name") or "Home Team",
            "logo": home.get("logo"),
        },
        "away_team": {
            "id": away.get("id"),
            "name": away.get("name") or "Away Team",
            "logo": away.get("logo"),
        },
        "score": {
            "home": goals.get("home"),
            "away": goals.get("away"),
        },
    }


def _normalize_football_data(item: Dict[str, Any]) -> Dict[str, Any]:
    competition = item.get("competition") or {}
    home = item.get("homeTeam") or {}
    away = item.get("awayTeam") or {}
    score = item.get("score") or {}
    full_time = score.get("fullTime") or {}
    half_time = score.get("halfTime") or {}
    status_raw = item.get("status") or ""
    label = _football_data_status_label(status_raw)
    kickoff, match_date, kickoff_tunis = _kickoff_fields(item.get("utcDate") or "")

    minute_value = item.get("minute")
    minute = minute_value if label == "LIVE" and isinstance(minute_value, int) else None

    home_score = full_time.get("home")
    away_score = full_time.get("away")
    if label == "LIVE" and home_score is None and away_score is None and status_raw.upper() == "PAUSED":
        home_score = half_time.get("home")
        away_score = half_time.get("away")

    return {
        "id": item.get("id"),
        "provider": "football-data",
        "kickoff": kickoff,
        "kickoff_tunis": kickoff_tunis,
        "match_date": match_date,
        "status": status_raw,
        "status_label": label,
        "minute": minute,
        "league": {
            "id": competition.get("id"),
            "name": competition.get("name") or "Unknown League",
            "logo": competition.get("emblem"),
            "round": f"Matchday {item.get('matchday')}" if item.get("matchday") else item.get("stage"),
        },
        "home_team": {
            "id": home.get("id"),
            "name": home.get("shortName") or home.get("name") or "Home Team",
            "logo": home.get("crest"),
        },
        "away_team": {
            "id": away.get("id"),
            "name": away.get("shortName") or away.get("name") or "Away Team",
            "logo": away.get("crest"),
        },
        "score": {
            "home": home_score,
            "away": away_score,
        },
    }


def _normalize_sportmonks(item: Dict[str, Any]) -> Dict[str, Any]:
    status = item.get("status") or {}
    is_live = bool(status.get("is_live"))
    is_finished = bool(status.get("is_finished"))
    state_name = status.get("name") or ""
    if is_live:
        label = "LIVE"
    elif is_finished:
        label = "FT"
    elif "postpon" in state_name.lower():
        label = "PST"
    else:
        label = "NS"

    starting_at = item.get("starting_at") or ""
    kickoff, match_date, kickoff_tunis = _kickoff_fields(starting_at)
    league = item.get("league") or {}
    home = item.get("home_team") or {}
    away = item.get("away_team") or {}
    score = item.get("score") or {}

    return {
        "id": item.get("id"),
        "provider": "sportmonks",
        "kickoff": kickoff,
        "kickoff_tunis": kickoff_tunis,
        "match_date": match_date,
        "status": status.get("short") or state_name or label,
        "status_label": label,
        "minute": None,
        "league": {
            "id": league.get("id"),
            "name": league.get("name") or "Unknown League",
            "logo": league.get("logo"),
            "round": league.get("round"),
        },
        "home_team": {
            "id": home.get("id"),
            "name": home.get("name") or "Home Team",
            "logo": home.get("logo"),
        },
        "away_team": {
            "id": away.get("id"),
            "name": away.get("name") or "Away Team",
            "logo": away.get("logo"),
        },
        "score": {
            "home": score.get("home") if score.get("home") is not None else home.get("score"),
            "away": score.get("away") if score.get("away") is not None else away.get("score"),
        },
    }


async def _fetch_api_football(from_date: str, to_date: str, live: bool) -> List[Dict[str, Any]]:
    service = APIFootballFixtureService()
    if live:
        data = await service.get_raw_fixtures(live="all")
    else:
        data = await service.get_raw_fixtures(**{"from": from_date, "to": to_date})
    fixtures = data.get("fixtures", []) or []
    return [_normalize_api_football(f) for f in fixtures]


async def _fetch_football_data(from_date: str, to_date: str, live: bool) -> List[Dict[str, Any]]:
    service = FootballMatchService()
    if not service._is_key_configured():
        raise FootballDataAuthError("FOOTBALL_DATA_API_KEY is not configured", status_code=401)

    if live:
        results = await asyncio.gather(
            service.get_matches(status="IN_PLAY"),
            service.get_matches(status="PAUSED"),
            return_exceptions=True,
        )
        errors = [r for r in results if isinstance(r, Exception)]
        if len(errors) == len(results):
            raise errors[0]
        matches: List[Dict[str, Any]] = []
        for res in results:
            if isinstance(res, Exception):
                continue
            if res.get("available") is False:
                continue
            matches.extend(res.get("matches", []) or [])
        return [_normalize_football_data(m) for m in matches]

    data = await service.get_matches(date_from=from_date, date_to=to_date)
    if data.get("available") is False:
        raise FootballDataAuthError(data.get("message", "football-data unavailable"), status_code=401)
    matches = data.get("matches", []) or []
    return [_normalize_football_data(m) for m in matches]


async def _fetch_sportmonks(from_date: str, to_date: str, live: bool) -> List[Dict[str, Any]]:
    if live:
        fixtures = await sportmonks_calendar_service.get_livescores()
    elif from_date == to_date:
        fixtures = await sportmonks_calendar_service.get_fixtures_by_date(from_date)
    else:
        fixtures = await sportmonks_calendar_service.get_calendar(from_date, to_date)
    return [_normalize_sportmonks(f) for f in fixtures]


async def _fetch_five_dollar(from_date: str, to_date: str, live: bool) -> List[Dict[str, Any]]:
    service = FiveDollarFixtureService()
    if live:
        fixtures = await service.get_live_fixtures()
    else:
        fixtures = await service.get_fixtures_for_dates(from_date, to_date)
    return [_normalize_five_dollar(f) for f in fixtures]


async def _fetch_highlightly(from_date: str, to_date: str, live: bool) -> List[Dict[str, Any]]:
    service = HighlightlyFixtureService()
    if live:
        matches = await service.get_live_matches(from_date)
    else:
        matches = await service.get_matches_for_dates(from_date, to_date)
    return [_normalize_highlightly(m) for m in matches]


_PROVIDER_FETCHERS = {
    "5dollarfootball": _fetch_five_dollar,
    "five-dollar-football": _fetch_five_dollar,
    "highlightly": _fetch_highlightly,
    "football-data": _fetch_football_data,
    "sportmonks": _fetch_sportmonks,
    "api-football": _fetch_api_football,
}


def _is_rate_limit_error(provider: str, err: Exception) -> bool:
    if isinstance(
        err,
        (
            APIFootballRateLimitError,
            FootballDataRateLimitError,
            FiveDollarRateLimitError,
            HighlightlyRateLimitError,
        ),
    ):
        return True
    text = str(err).lower()
    return provider in {"sportmonks", "5dollarfootball", "five-dollar-football", "highlightly"} and (
        "429" in text or "rate limit" in text or "too many" in text or "quota" in text
    )


async def _fetch_provider(provider: str, from_date: str, to_date: str, live: bool) -> List[Dict[str, Any]]:
    fetcher = _PROVIDER_FETCHERS[provider]
    return await fetcher(from_date, to_date, live)


class MatchesAggregatorService:
    """
    Unified match feed across 5DollarFootballAPI, Highlightly, football-data.org,
    Sportmonks and API-Football.

    - Real provider data only; no mock or invented matches.
    - Results are cached in memory: 60s for live, 10 min for fixtures/calendar.
    - A short-lived stale cache is returned only when all providers fail.
    - Provider rate-limit responses are never retried in a loop and fall back to
      the next configured provider; if none succeed an honest error is raised.
    """

    def __init__(self, providers: Optional[List[str]] = None) -> None:
        self._providers_override = providers

    def _providers(self) -> List[str]:
        if self._providers_override is not None:
            return list(self._providers_override)
        return _configured_providers()

    def _cache_get(self, key: str) -> Optional[Dict[str, Any]]:
        entry = _AGGREGATE_CACHE.get(key)
        if not entry:
            return None
        expires_at, data = entry
        if expires_at > time.monotonic():
            return data
        return None

    def _cache_get_stale(self, key: str) -> Optional[Dict[str, Any]]:
        entry = _AGGREGATE_CACHE.get(key)
        if not entry:
            return None
        expires_at, data = entry
        if expires_at + STALE_CACHE_TTL_SECONDS > time.monotonic():
            return data
        _AGGREGATE_CACHE.pop(key, None)
        return None

    def _cache_set(self, key: str, data: Dict[str, Any], ttl_seconds: int) -> None:
        if len(_AGGREGATE_CACHE) >= 500:
            _AGGREGATE_CACHE.pop(next(iter(_AGGREGATE_CACHE)), None)
        _AGGREGATE_CACHE[key] = (time.monotonic() + ttl_seconds, data)

    async def _get_matches(
        self,
        cache_key: str,
        from_date: str,
        to_date: str,
        live: bool,
    ) -> Dict[str, Any]:
        ttl = LIVE_CACHE_TTL_SECONDS if live else FIXTURES_CACHE_TTL_SECONDS
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        providers = self._providers()
        if not providers:
            raise MatchesUnavailableError(
                "No football data provider is configured. Set FIVE_DOLLAR_FOOTBALL_API_KEY, "
                "HIGHLIGHTLY_API_KEY, FOOTBALL_DATA_API_KEY, SPORTMONKS_API_TOKEN or "
                "API_FOOTBALL_KEY on the backend."
            )

        errors: List[Tuple[str, Exception]] = []
        empty_provider: Optional[str] = None

        for provider in providers:
            try:
                matches = await _fetch_provider(provider, from_date, to_date, live)
            except Exception as err:  # noqa: BLE001 - classified below
                logger.warning("Provider %s failed: %s", provider, err)
                errors.append((provider, err))
                continue

            if live:
                matches = [m for m in matches if m.get("status_label") == "LIVE"]
            else:
                matches = [m for m in matches if from_date <= (m.get("match_date") or "") <= to_date]

            matches.sort(key=lambda m: (m.get("kickoff") or "", str(m.get("id") or "")))

            if matches:
                result = {
                    "timezone": "Africa/Tunis",
                    "count": len(matches),
                    "provider": provider,
                    "from": from_date if not live else None,
                    "to": to_date if not live else None,
                    "stale": False,
                    "stale_reason": None,
                    "matches": matches,
                }
                self._cache_set(cache_key, result, ttl)
                return result

            if empty_provider is None:
                empty_provider = provider

        if empty_provider is not None:
            result = {
                "timezone": "Africa/Tunis",
                "count": 0,
                "provider": empty_provider,
                "from": from_date if not live else None,
                "to": to_date if not live else None,
                "stale": False,
                "stale_reason": None,
                "matches": [],
            }
            self._cache_set(cache_key, result, ttl)
            return result

        is_rate_limited = any(_is_rate_limit_error(p, e) for p, e in errors)
        stale = self._cache_get_stale(cache_key)
        if stale is not None:
            stale_result = dict(stale)
            stale_result["stale"] = True
            stale_result["stale_reason"] = (
                "rate_limit" if is_rate_limited else "provider_unavailable"
            )
            return stale_result

        if is_rate_limited:
            raise MatchesRateLimitError(
                "Football data provider rate limit reached. Please try again shortly."
            )
        raise MatchProviderError("Football data providers are currently unavailable.")

    async def get_today(self, target_date: Optional[str] = None) -> Dict[str, Any]:
        day = target_date or tunis_today()
        return await self._get_matches(f"fixtures:{day}:{day}", day, day, live=False)

    async def get_live(self) -> Dict[str, Any]:
        today = tunis_today()
        result = await self._get_matches("live", today, today, live=True)
        return result

    async def get_calendar(self, from_date: str, to_date: str) -> Dict[str, Any]:
        return await self._get_matches(
            f"calendar:{from_date}:{to_date}", from_date, to_date, live=False
        )


def validate_date_str(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def validate_calendar_range(from_date: str, to_date: str) -> None:
    start = validate_date_str(from_date)
    end = validate_date_str(to_date)
    if end < start:
        raise ValueError("'to' must be on or after 'from'.")
    if (end - start).days + 1 > MAX_CALENDAR_DAYS:
        raise ValueError("Calendar range must not exceed 7 days.")


matches_service = MatchesAggregatorService()
