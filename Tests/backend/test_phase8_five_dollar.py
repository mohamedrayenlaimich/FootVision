import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.services.five_dollar_football.client import (
    FiveDollarAuthError,
    FiveDollarClient,
    FiveDollarRateLimitError,
    FiveDollarTimeoutError,
    clear_five_dollar_quota_state,
)
from app.services.five_dollar_football.fixtures import FiveDollarFixtureService
from app.services.highlightly.client import HighlightlyRateLimitError
from app.services.highlightly.fixtures import HighlightlyFixtureService
from app.services.matches_aggregator import (
    _configured_providers,
    _fetch_five_dollar,
    _fetch_highlightly,
    _fetch_provider,
    _normalize_five_dollar,
    _normalize_highlightly,
    clear_matches_cache,
)
from main import app

client = TestClient(app)


def test_configured_providers_prefers_five_dollar_then_fallbacks():
    with patch.object(settings, "FIVE_DOLLAR_FOOTBALL_API_KEY", "test-five-dollar"), patch.object(
        settings, "HIGHLIGHTLY_API_KEY", "test-highlightly"
    ), patch.object(settings, "FOOTBALL_DATA_API_KEY", "test-football-data"), patch.object(
        settings, "SPORTMONKS_API_TOKEN", "test-sportmonks"
    ), patch.object(settings, "API_FOOTBALL_KEY", "test-api-football"):
        providers = _configured_providers()
    assert providers == [
        "5dollarfootball",
        "highlightly",
        "football-data",
        "sportmonks",
        "api-football",
    ]


def test_configured_providers_ignores_placeholder_five_dollar_key():
    with patch.object(settings, "FIVE_DOLLAR_FOOTBALL_API_KEY", "fb_live_your_key"), patch.object(
        settings, "HIGHLIGHTLY_API_KEY", ""
    ), patch.object(settings, "FOOTBALL_DATA_API_KEY", ""), patch.object(
        settings, "SPORTMONKS_API_TOKEN", ""
    ), patch.object(settings, "API_FOOTBALL_KEY", ""):
        providers = _configured_providers()
    assert providers == []


def test_five_dollar_client_sends_bearer_auth_and_returns_payload():
    football_client = FiveDollarClient(
        api_key="test_key_123",
        base_url="https://api.5dollarfootballapi.com/v1",
    )
    response = httpx.Response(200, json={"success": 1, "data": [{"id": 1}]})

    async def run():
        with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=response) as mocked:
            data = await football_client.get("fixtures", params={"status": "live"})
            assert data["data"][0]["id"] == 1
            kwargs = mocked.await_args.kwargs
            assert kwargs["headers"]["Authorization"] == "Bearer test_key_123"
            assert kwargs["params"] == {"status": "live"}
            assert mocked.await_args.args[0] == "https://api.5dollarfootballapi.com/v1/fixtures"

    asyncio.run(run())


@pytest.mark.asyncio
async def test_five_dollar_client_auth_rate_limit_and_timeout_errors():
    football_client = FiveDollarClient(api_key="test_key_123")

    with patch(
        "httpx.AsyncClient.get",
        new_callable=AsyncMock,
        return_value=httpx.Response(
            401,
            json={"success": 0, "error": {"code": "invalid_key", "message": "Bad key"}},
        ),
    ):
        with pytest.raises(FiveDollarAuthError):
            await football_client.get("fixtures")

    with patch(
        "httpx.AsyncClient.get",
        new_callable=AsyncMock,
        return_value=httpx.Response(
            429,
            json={"success": 0, "error": {"code": "rate_limit", "message": "Slow down"}},
            headers={"retry-after": "30"},
        ),
    ):
        with pytest.raises(FiveDollarRateLimitError):
            await football_client.get("fixtures")

    with pytest.raises(FiveDollarRateLimitError):
        await football_client.get("fixtures")

    clear_five_dollar_quota_state()
    football_client = FiveDollarClient(api_key="test_key_123")
    with patch("httpx.AsyncClient.get", side_effect=httpx.TimeoutException("timeout")):
        with pytest.raises(FiveDollarTimeoutError):
            await football_client.get("fixtures")


@pytest.mark.asyncio
async def test_five_dollar_client_local_hourly_quota_guard():
    football_client = FiveDollarClient(api_key="test_key_123")
    response = httpx.Response(200, json={"success": 1, "data": []})

    with patch(
        "app.services.five_dollar_football.client.FIVE_DOLLAR_HOURLY_QUOTA",
        2,
    ), patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=response) as mocked:
        await football_client.get("fixtures")
        await football_client.get("fixtures")
        with pytest.raises(FiveDollarRateLimitError) as exc_info:
            await football_client.get("fixtures")
        assert "hourly quota guard" in str(exc_info.value).lower()
        assert mocked.await_count == 2


@pytest.mark.asyncio
async def test_five_dollar_service_date_window_pagination_and_live_params():
    mock_client = AsyncMock()
    mock_client.get.side_effect = [
        {"data": [{"id": 1}], "pagination": {"has_more": True}},
        {"data": [{"id": 2}], "pagination": {"has_more": False}},
    ]
    service = FiveDollarFixtureService(client=mock_client)

    rows = await service.get_fixtures_for_date("2026-03-22")
    assert [row["id"] for row in rows] == [1, 2]
    first_params = mock_client.get.await_args_list[0].kwargs["params"]
    second_params = mock_client.get.await_args_list[1].kwargs["params"]
    expected_start = int(datetime(2026, 3, 21, 23, tzinfo=timezone.utc).timestamp())
    expected_end = int(datetime(2026, 3, 22, 23, tzinfo=timezone.utc).timestamp())
    assert first_params["start_time"] == expected_start
    assert first_params["end_time"] == expected_end
    assert first_params["status"] == "all"
    assert first_params["page"] == 1
    assert first_params["per_page"] == 100
    assert second_params["page"] == 2

    mock_client.get.reset_mock()
    mock_client.get.side_effect = None
    mock_client.get.return_value = {"data": [], "pagination": {"has_more": False}}
    await service.get_live_fixtures()
    live_params = mock_client.get.await_args.kwargs["params"]
    assert live_params["status"] == "live"
    assert live_params["per_page"] == 500


def test_five_dollar_normalization_live_finished_and_unknown():
    live = _normalize_five_dollar(
        {
            "id": 422841891,
            "league": {"id": 39, "name": "Premier League"},
            "teams": {
                "home": {"id": 1, "name": "Arsenal"},
                "away": {"id": 2, "name": "Chelsea"},
            },
            "kickoff_utc": "2026-03-22T19:00:00+00:00",
            "status": "in_play",
            "status_code": "63",
            "goals": {"home": 2, "away": 1},
            "odds": {"1x2": {"opening": {"home": 1.5}}},
        }
    )
    assert live["provider"] == "5dollarfootball"
    assert live["status_label"] == "LIVE"
    assert live["minute"] == 63
    assert live["match_date"] == "2026-03-22"
    assert live["kickoff_tunis"] == "20:00"
    assert live["home_team"] == {"id": 1, "name": "Arsenal", "logo": None}
    assert live["away_team"] == {"id": 2, "name": "Chelsea", "logo": None}
    assert live["league"]["name"] == "Premier League"
    assert live["score"] == {"home": 2, "away": 1}
    assert "odds" not in live

    finished = _normalize_five_dollar(
        {
            "id": 2,
            "teams": {"home": {"name": "A"}, "away": {"name": "B"}},
            "kickoff_ts": 1774215600,
            "status": "finished",
            "status_code": "full",
            "goals": {"home": 1, "away": 0},
        }
    )
    assert finished["status_label"] == "FT"
    assert finished["minute"] is None
    assert finished["kickoff"].endswith("Z")
    assert finished["score"] == {"home": 1, "away": 0}

    unknown = _normalize_five_dollar(
        {
            "id": 3,
            "teams": {"home": {"name": "A"}, "away": {"name": "B"}},
            "kickoff_utc": "2026-03-22T12:00:00Z",
            "status": "unknown",
            "status_reason": "kickoff_unconfirmed",
        }
    )
    assert unknown["status_label"] == "UNKNOWN"
    assert unknown["minute"] is None


@pytest.mark.asyncio
async def test_five_dollar_fetcher_uses_service_for_date_and_live():
    raw_fixture = {
        "id": 10,
        "teams": {"home": {"name": "A"}, "away": {"name": "B"}},
        "kickoff_utc": "2026-03-22T12:00:00Z",
        "status": "scheduled",
        "goals": {"home": None, "away": None},
    }
    with patch.object(
        FiveDollarFixtureService,
        "get_fixtures_for_dates",
        new_callable=AsyncMock,
        return_value=[raw_fixture],
    ) as mocked:
        matches = await _fetch_five_dollar("2026-03-22", "2026-03-28", False)
        mocked.assert_awaited_once_with("2026-03-22", "2026-03-28")
    assert len(matches) == 1
    assert matches[0]["provider"] == "5dollarfootball"
    assert matches[0]["status_label"] == "NS"

    with patch.object(
        FiveDollarFixtureService,
        "get_live_fixtures",
        new_callable=AsyncMock,
        return_value=[dict(raw_fixture, status="in_play", status_code="12", goals={"home": 0, "away": 0})],
    ) as mocked_live:
        live_matches = await _fetch_five_dollar("2026-03-22", "2026-03-22", True)
        mocked_live.assert_awaited_once()
    assert live_matches[0]["minute"] == 12


def test_highlightly_normalization_status_clock_and_score():
    live = _normalize_highlightly(
        {
            "id": 489389,
            "round": "Regular Season - 32",
            "date": "2026-03-22T15:30:00.000Z",
            "league": {"id": 133, "name": "Ligue 1", "logo": "https://example.test/l.png"},
            "homeTeam": {"id": 1, "name": "Home", "logo": "https://example.test/h.png"},
            "awayTeam": {"id": 2, "name": "Away", "logo": "https://example.test/a.png"},
            "state": {
                "description": "Second half",
                "clock": 67,
                "score": {"current": "3 - 1"},
            },
            "odds": {"1x2": {}},
        }
    )
    assert live["provider"] == "highlightly"
    assert live["status_label"] == "LIVE"
    assert live["minute"] == 67
    assert live["score"] == {"home": 3, "away": 1}
    assert live["kickoff_tunis"] == "16:30"
    assert live["league"]["round"] == "Regular Season - 32"
    assert "odds" not in live

    finished = _normalize_highlightly(
        {
            "id": 2,
            "date": "2026-03-22T15:30:00.000Z",
            "homeTeam": {"name": "A"},
            "awayTeam": {"name": "B"},
            "state": {"description": "Finished after penalties", "score": {"current": "1 - 1"}},
        }
    )
    assert finished["status_label"] == "FT"
    assert finished["minute"] is None
    assert finished["score"] == {"home": 1, "away": 1}


@pytest.mark.asyncio
async def test_highlightly_service_pagination_and_fetcher():
    mock_client = AsyncMock()
    mock_client.get.side_effect = [
        {
            "data": [{"id": 1}],
            "pagination": {"totalCount": 200, "offset": 100, "limit": 100},
        },
        {
            "data": [{"id": 2}],
            "pagination": {"totalCount": 200, "offset": 200, "limit": 100},
        },
    ]
    service = HighlightlyFixtureService(client=mock_client)
    rows = await service.get_matches_for_date("2026-03-22")
    assert [row["id"] for row in rows] == [1, 2]
    assert mock_client.get.await_args_list[0].kwargs["params"] == {
        "date": "2026-03-22",
        "timezone": "Africa/Tunis",
        "limit": 100,
        "offset": 0,
    }
    assert mock_client.get.await_args_list[1].kwargs["params"]["offset"] == 100

    raw_fixture = {
        "id": 20,
        "date": "2026-03-22T12:00:00Z",
        "homeTeam": {"name": "A"},
        "awayTeam": {"name": "B"},
        "state": {"description": "Not started", "score": {"current": "0 - 0"}},
    }
    with patch.object(
        HighlightlyFixtureService,
        "get_matches_for_dates",
        new_callable=AsyncMock,
        return_value=[raw_fixture],
    ) as mocked:
        matches = await _fetch_highlightly("2026-03-22", "2026-03-28", False)
        mocked.assert_awaited_once_with("2026-03-22", "2026-03-28")
    assert matches[0]["provider"] == "highlightly"
    assert matches[0]["status_label"] == "NS"


@pytest.mark.asyncio
async def test_primary_five_dollar_rate_limit_falls_back_to_highlightly():
    async def fake_fetch(provider, from_date, to_date, live):
        if provider == "5dollarfootball":
            raise FiveDollarRateLimitError("quota guard", status_code=429)
        if provider == "highlightly":
            raise HighlightlyRateLimitError("quota", status_code=429)
        return [
            {
                "id": 303,
                "provider": "football-data",
                "kickoff": "2026-03-22T19:00:00Z",
                "kickoff_tunis": "20:00",
                "match_date": "2026-03-22",
                "status": "SCHEDULED",
                "status_label": "NS",
                "minute": None,
                "league": {"id": 1, "name": "League"},
                "home_team": {"id": 1, "name": "A"},
                "away_team": {"id": 2, "name": "B"},
                "score": {"home": None, "away": None},
            }
        ]

    with patch(
        "app.services.matches_aggregator._configured_providers",
        return_value=["5dollarfootball", "highlightly", "football-data"],
    ), patch("app.services.matches_aggregator._fetch_provider", side_effect=fake_fetch):
        res = client.get("/api/v1/matches/today?date=2026-03-22")
    assert res.status_code == 200
    data = res.json()
    assert data["provider"] == "football-data"
    assert data["stale"] is False
    assert data["attribution"] == "Football data by 5DollarFootballAPI"


def test_response_includes_attribution_and_stale_metadata():
    with patch(
        "app.services.matches_aggregator._configured_providers",
        return_value=["5dollarfootball"],
    ), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        return_value=[],
    ):
        res = client.get("/api/v1/matches/today?date=2026-03-22")
    assert res.status_code == 200
    data = res.json()
    assert data["stale"] is False
    assert data["stale_reason"] is None
    assert data["attribution"] == "Football data by 5DollarFootballAPI"


def test_stale_cache_is_returned_honestly_when_providers_fail_after_ttl():
    match = {
        "id": 101,
        "provider": "5dollarfootball",
        "kickoff": "2026-03-22T19:00:00Z",
        "kickoff_tunis": "20:00",
        "match_date": "2026-03-22",
        "status": "in_play",
        "status_label": "LIVE",
        "minute": 63,
        "league": {"id": 1, "name": "League"},
        "home_team": {"id": 1, "name": "A"},
        "away_team": {"id": 2, "name": "B"},
        "score": {"home": None, "away": None},
    }
    clear_matches_cache()
    with patch(
        "app.services.matches_aggregator._configured_providers",
        return_value=["5dollarfootball"],
    ), patch(
        "app.services.matches_aggregator.LIVE_CACHE_TTL_SECONDS",
        0,
    ), patch(
        "app.services.matches_aggregator._fetch_provider",
        new_callable=AsyncMock,
        side_effect=[[match], RuntimeError("provider down")],
    ):
        first = client.get("/api/v1/matches/live")
        second = client.get("/api/v1/matches/live")
    assert first.status_code == 200
    assert first.json()["stale"] is False
    assert second.status_code == 200
    second_data = second.json()
    assert second_data["stale"] is True
    assert second_data["stale_reason"] == "provider_unavailable"
    assert second_data["count"] == 1
    assert second_data["matches"][0]["id"] == 101


@pytest.mark.asyncio
async def test_fetch_provider_dispatch_includes_five_dollar_alias():
    mock_fetch = AsyncMock(return_value=[])
    with patch.dict(
        "app.services.matches_aggregator._PROVIDER_FETCHERS",
        {"5dollarfootball": mock_fetch},
    ):
        result = await _fetch_provider("5dollarfootball", "2026-03-22", "2026-03-22", False)
    assert result == []
    mock_fetch.assert_awaited_once()
