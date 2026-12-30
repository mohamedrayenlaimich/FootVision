from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.services.api_football.client import APIFootballRateLimitError
from app.services.matches_aggregator import (
    FIXTURES_CACHE_TTL_SECONDS,
    LIVE_CACHE_TTL_SECONDS,
    _fetch_api_football,
    _fetch_football_data,
    _fetch_sportmonks,
    _normalize_football_data,
    _normalize_sportmonks,
    _fetch_provider,
)
from main import app

client = TestClient(app)

MOCK_NORMALIZED_MATCH = {
    "id": 101,
    "provider": "api-football",
    "kickoff": "2026-03-22T19:00:00Z",
    "kickoff_tunis": "20:00",
    "match_date": "2026-03-22",
    "status": "2H",
    "status_label": "LIVE",
    "minute": 63,
    "league": {"id": 39, "name": "Premier League", "logo": "https://example.test/pl.png", "round": "Regular Season"},
    "home_team": {"id": 1, "name": "Arsenal", "logo": "https://example.test/ars.png"},
    "away_team": {"id": 2, "name": "Chelsea", "logo": "https://example.test/che.png"},
    "score": {"home": 2, "away": 1},
}


def _with_provider(provider="api-football"):
    return patch(
        "app.services.matches_aggregator._configured_providers",
        return_value=[provider],
    )


def test_timezone_constants_and_ttls():
    assert LIVE_CACHE_TTL_SECONDS == 60
    assert FIXTURES_CACHE_TTL_SECONDS == 600


def test_today_endpoint_success_with_mocked_provider():
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        return_value=[dict(MOCK_NORMALIZED_MATCH)],
    ) as fetch_mock:
        res = client.get("/api/v1/matches/today?date=2026-03-22")
        assert res.status_code == 200
        data = res.json()
        assert data["count"] == 1
        assert data["timezone"] == "Africa/Tunis"
        assert data["date"] == "2026-03-22"
        assert data["provider"] == "api-football"
        match = data["matches"][0]
        assert match["home_team"]["name"] == "Arsenal"
        assert match["away_team"]["logo"] == "https://example.test/che.png"
        assert match["league"]["name"] == "Premier League"
        assert match["kickoff_tunis"] == "20:00"
        assert match["status_label"] == "LIVE"
        assert match["minute"] == 63
        assert match["score"] == {"home": 2, "away": 1}
        assert fetch_mock.await_count == 1


def test_today_endpoint_filters_other_tunis_dates():
    other_day = dict(MOCK_NORMALIZED_MATCH, id=102, match_date="2026-03-23")
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        return_value=[dict(MOCK_NORMALIZED_MATCH), other_day],
    ):
        res = client.get("/api/v1/matches/today?date=2026-03-22")
        assert res.status_code == 200
        data = res.json()
        assert data["count"] == 1
        assert data["matches"][0]["id"] == 101


def test_today_endpoint_rejects_invalid_calendar_date():
    res = client.get("/api/v1/matches/today?date=2026-13-40")
    assert res.status_code == 400


def test_live_endpoint_returns_only_live_and_caches_60s():
    finished = dict(MOCK_NORMALIZED_MATCH, id=200, status="FT", status_label="FT", minute=90)
    scheduled = dict(MOCK_NORMALIZED_MATCH, id=201, status="NS", status_label="NS", minute=None)
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        return_value=[dict(MOCK_NORMALIZED_MATCH), finished, scheduled],
    ) as fetch_mock:
        first = client.get("/api/v1/matches/live")
        second = client.get("/api/v1/matches/live")
        assert first.status_code == 200
        assert second.status_code == 200
        data = first.json()
        assert data["count"] == 1
        assert data["matches"][0]["status_label"] == "LIVE"
        assert data["matches"][0]["minute"] == 63
        assert fetch_mock.await_count == 1


def test_calendar_endpoint_success_and_max_7_days():
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        return_value=[dict(MOCK_NORMALIZED_MATCH)],
    ):
        ok = client.get("/api/v1/matches/calendar?from=2026-03-22&to=2026-03-28")
        assert ok.status_code == 200
        data = ok.json()
        assert data["from"] == "2026-03-22"
        assert data["to"] == "2026-03-28"
        assert data["count"] == 1

        too_long = client.get("/api/v1/matches/calendar?from=2026-03-22&to=2026-03-29")
        assert too_long.status_code == 400
        assert "7 days" in too_long.json()["detail"]

        reversed_range = client.get("/api/v1/matches/calendar?from=2026-03-28&to=2026-03-22")
        assert reversed_range.status_code == 400


def test_calendar_endpoint_requires_from_and_to():
    res = client.get("/api/v1/matches/calendar")
    assert res.status_code == 422


def test_missing_keys_returns_honest_503():
    with patch("app.services.matches_aggregator._configured_providers", return_value=[]):
        res = client.get("/api/v1/matches/live")
        assert res.status_code == 503
        detail = res.json()["detail"]
        assert "API_FOOTBALL_KEY" in detail
        assert "FOOTBALL_DATA_API_KEY" in detail
        assert "SPORTMONKS_API_TOKEN" in detail


def test_empty_provider_result_returns_empty_not_invented_matches():
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        return_value=[],
    ):
        res = client.get("/api/v1/matches/today?date=2026-03-22")
        assert res.status_code == 200
        data = res.json()
        assert data["count"] == 0
        assert data["matches"] == []


def test_rate_limit_returns_429():
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        side_effect=APIFootballRateLimitError("quota exceeded", status_code=429),
    ):
        res = client.get("/api/v1/matches/live")
        assert res.status_code == 429
        assert "rate limit" in res.json()["detail"].lower()


def test_rate_limited_provider_falls_back_to_next_provider():
    async def fake_fetch(provider, from_date, to_date, live):
        if provider == "api-football":
            raise APIFootballRateLimitError("quota exceeded", status_code=429)
        return [dict(MOCK_NORMALIZED_MATCH, provider="football-data", id=303)]

    with patch(
        "app.services.matches_aggregator._configured_providers",
        return_value=["api-football", "football-data"],
    ), patch("app.services.matches_aggregator._fetch_provider", side_effect=fake_fetch):
        res = client.get("/api/v1/matches/today?date=2026-03-22")
        assert res.status_code == 200
        data = res.json()
        assert data["provider"] == "football-data"
        assert data["count"] == 1


def test_all_providers_fail_returns_502():
    with _with_provider(), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        side_effect=RuntimeError("network down"),
    ):
        res = client.get("/api/v1/matches/today?date=2026-03-22")
        assert res.status_code == 502


@pytest.mark.asyncio
async def test_api_football_fetcher_normalizes_logos_minute_and_timezone():
    raw = {
        "results": 1,
        "fixtures": [
            {
                "fixture_id": 555,
                "date": "2026-03-22T19:00:00Z",
                "status": {"long": "Second Half", "short": "2H", "elapsed": 63},
                "league": {"id": 39, "name": "Premier League", "logo": "https://example.test/l.png", "round": "Round 30"},
                "home_team": {"id": 1, "name": "Arsenal", "logo": "https://example.test/a.png"},
                "away_team": {"id": 2, "name": "Chelsea", "logo": "https://example.test/c.png"},
                "goals": {"home": 2, "away": 1},
            }
        ],
    }
    with patch(
        "app.services.matches_aggregator.APIFootballFixtureService.get_raw_fixtures",
        new_callable=AsyncMock,
        return_value=raw,
    ):
        matches = await _fetch_api_football("2026-03-22", "2026-03-22", False)
    assert len(matches) == 1
    m = matches[0]
    assert m["provider"] == "api-football"
    assert m["id"] == 555
    assert m["status_label"] == "LIVE"
    assert m["minute"] == 63
    assert m["kickoff_tunis"] == "20:00"
    assert m["match_date"] == "2026-03-22"
    assert m["home_team"]["logo"] == "https://example.test/a.png"


@pytest.mark.asyncio
async def test_football_data_fetcher_normalizes_crest_and_status():
    raw = {
        "count": 1,
        "matches": [
            {
                "id": 777,
                "utcDate": "2026-03-22T14:00:00Z",
                "status": "IN_PLAY",
                "minute": 71,
                "competition": {"id": 2021, "name": "Premier League", "emblem": "https://example.test/pl.png"},
                "homeTeam": {"id": 1, "name": "Arsenal", "shortName": "Arsenal FC", "crest": "https://example.test/a.png"},
                "awayTeam": {"id": 2, "name": "Chelsea", "crest": "https://example.test/c.png"},
                "score": {"fullTime": {"home": 1, "away": 0}},
            }
        ],
    }
    with patch(
        "app.services.matches_aggregator.FootballMatchService._is_key_configured",
        return_value=True,
    ), patch(
        "app.services.matches_aggregator.FootballMatchService.get_matches",
        new_callable=AsyncMock,
        return_value=raw,
    ):
        matches = await _fetch_football_data("2026-03-22", "2026-03-22", False)
    assert len(matches) == 1
    m = matches[0]
    assert m["provider"] == "football-data"
    assert m["status_label"] == "LIVE"
    assert m["minute"] == 71
    assert m["kickoff_tunis"] == "15:00"
    assert m["home_team"]["name"] == "Arsenal FC"
    assert m["home_team"]["logo"] == "https://example.test/a.png"
    assert m["score"] == {"home": 1, "away": 0}


@pytest.mark.asyncio
async def test_sportmonks_fetcher_normalizes_live_scores():
    fixture = {
        "id": 888,
        "starting_at": "2026-03-22 17:30:00",
        "status": {"name": "2nd half", "short": "2H", "is_live": True, "is_finished": False},
        "league": {"id": 8, "name": "Premier League", "logo": "https://example.test/pl.png", "round": "30"},
        "home_team": {"id": 10, "name": "Home FC", "logo": "https://example.test/h.png", "score": 3},
        "away_team": {"id": 20, "name": "Away FC", "logo": "https://example.test/a.png", "score": 2},
        "score": {"home": 3, "away": 2},
    }
    with patch(
        "app.services.matches_aggregator.sportmonks_calendar_service.get_livescores",
        new_callable=AsyncMock,
        return_value=[fixture],
    ):
        matches = await _fetch_sportmonks("2026-03-22", "2026-03-22", True)
    assert len(matches) == 1
    m = matches[0]
    assert m["provider"] == "sportmonks"
    assert m["status_label"] == "LIVE"
    assert m["minute"] is None
    assert m["kickoff_tunis"] == "18:30"
    assert m["score"] == {"home": 3, "away": 2}
    assert m["home_team"]["logo"] == "https://example.test/h.png"


def test_football_data_status_mapping_ft_ns():
    finished = _normalize_football_data(
        {"id": 1, "utcDate": "2026-03-22T12:00:00Z", "status": "FINISHED", "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"}, "score": {"fullTime": {"home": 2, "away": 2}}}
    )
    scheduled = _normalize_football_data(
        {"id": 2, "utcDate": "2026-03-22T12:00:00Z", "status": "SCHEDULED", "homeTeam": {"name": "A"}, "awayTeam": {"name": "B"}, "score": {"fullTime": {"home": None, "away": None}}}
    )
    assert finished["status_label"] == "FT"
    assert finished["minute"] is None
    assert scheduled["status_label"] == "NS"
    assert scheduled["score"] == {"home": None, "away": None}


def test_sportmonks_status_mapping_finished_and_scheduled():
    finished = _normalize_sportmonks(
        {"id": 1, "starting_at": "2026-03-22 12:00:00", "status": {"name": "FT", "is_live": False, "is_finished": True}, "home_team": {"name": "A"}, "away_team": {"name": "B"}, "score": {"home": 1, "away": 0}}
    )
    scheduled = _normalize_sportmonks(
        {"id": 2, "starting_at": "2026-03-22 18:00:00", "status": {"name": "Scheduled", "is_live": False, "is_finished": False}, "home_team": {"name": "A"}, "away_team": {"name": "B"}, "score": {}}
    )
    assert finished["status_label"] == "FT"
    assert scheduled["status_label"] == "NS"
    assert scheduled["score"] == {"home": None, "away": None}


@pytest.mark.asyncio
async def test_fetch_provider_dispatch():
    mock_fetch = AsyncMock(return_value=[])
    with patch.dict(
        "app.services.matches_aggregator._PROVIDER_FETCHERS",
        {"api-football": mock_fetch},
    ):
        result = await _fetch_provider("api-football", "2026-03-22", "2026-03-22", False)
    assert result == []
    mock_fetch.assert_awaited_once()
