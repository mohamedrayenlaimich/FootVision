from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from app.services.highlightly.client import HighlightlyClient

_MAX_PAGES = 50
_PAGE_LIMIT = 100


class HighlightlyFixtureService:
    def __init__(self, client: Optional[HighlightlyClient] = None):
        self.client = client or HighlightlyClient()

    async def get_matches_for_date(self, target_date: str) -> List[Dict[str, Any]]:
        matches: List[Dict[str, Any]] = []
        offset = 0
        page = 1
        while page <= _MAX_PAGES:
            payload = await self.client.get(
                "matches",
                params={
                    "date": target_date,
                    "timezone": "Africa/Tunis",
                    "limit": _PAGE_LIMIT,
                    "offset": offset,
                },
            )
            rows = payload.get("data") or []
            if not isinstance(rows, list) or not rows:
                break
            matches.extend(row for row in rows if isinstance(row, dict))

            pagination = payload.get("pagination") or {}
            if not isinstance(pagination, dict):
                break
            total_count = pagination.get("totalCount")
            try:
                total = int(total_count)
            except (TypeError, ValueError):
                break
            offset += _PAGE_LIMIT
            if offset >= total:
                break
            page += 1
        return matches

    async def get_matches_for_dates(
        self,
        from_date: str,
        to_date: str,
    ) -> List[Dict[str, Any]]:
        start_day = date.fromisoformat(from_date)
        end_day = date.fromisoformat(to_date)
        matches: List[Dict[str, Any]] = []
        current = start_day
        while current <= end_day:
            matches.extend(await self.get_matches_for_date(current.isoformat()))
            current += timedelta(days=1)
        return matches

    async def get_live_matches(self, target_date: str) -> List[Dict[str, Any]]:
        return await self.get_matches_for_date(target_date)
