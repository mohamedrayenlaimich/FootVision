from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.services.five_dollar_football.client import FiveDollarFootballClient

TUNIS_TZ = timezone(timedelta(hours=1))
_MAX_PAGES = 50


class FiveDollarFixtureService:
    def __init__(self, client: Optional[FiveDollarFootballClient] = None):
        self.client = client or FiveDollarFootballClient()

    async def _fetch_pages(
        self,
        params: Dict[str, Any],
        per_page: int,
    ) -> List[Dict[str, Any]]:
        fixtures: List[Dict[str, Any]] = []
        page = 1
        while page <= _MAX_PAGES:
            page_params = dict(params)
            page_params["page"] = page
            page_params["per_page"] = per_page
            payload = await self.client.get("fixtures", params=page_params)
            rows = payload.get("data") or []
            if not isinstance(rows, list):
                rows = []
            fixtures.extend(row for row in rows if isinstance(row, dict))
            pagination = payload.get("pagination") or {}
            if not isinstance(pagination, dict) or not pagination.get("has_more"):
                break
            page += 1
        return fixtures

    async def get_live_fixtures(self) -> List[Dict[str, Any]]:
        return await self._fetch_pages({"status": "live"}, per_page=500)

    async def get_fixtures_for_date(self, target_date: str) -> List[Dict[str, Any]]:
        day = date.fromisoformat(target_date)
        start_local = datetime.combine(day, time.min, tzinfo=TUNIS_TZ)
        end_local = start_local + timedelta(days=1)
        params = {
            "start_time": int(start_local.timestamp()),
            "end_time": int(end_local.timestamp()),
            "status": "all",
        }
        return await self._fetch_pages(params, per_page=100)

    async def get_fixtures_for_dates(
        self,
        from_date: str,
        to_date: str,
    ) -> List[Dict[str, Any]]:
        start_day = date.fromisoformat(from_date)
        end_day = date.fromisoformat(to_date)
        fixtures: List[Dict[str, Any]] = []
        current = start_day
        while current <= end_day:
            fixtures.extend(await self.get_fixtures_for_date(current.isoformat()))
            current += timedelta(days=1)
        return fixtures
