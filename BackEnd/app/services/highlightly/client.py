import logging
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger("highlightly.client")

_PLACEHOLDER_KEYS = {
    "",
    "your_api_key_here",
    "your_highlightly_api_key_here",
    "YOUR_API_KEY",
}


class HighlightlyError(Exception):
    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        payload: Optional[Any] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.payload = payload


class HighlightlyAuthError(HighlightlyError):
    pass


class HighlightlyNotFoundError(HighlightlyError):
    pass


class HighlightlyRateLimitError(HighlightlyError):
    pass


class HighlightlyTimeoutError(HighlightlyError):
    pass


class HighlightlyClient:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 12.0,
    ):
        self.api_key = api_key or settings.HIGHLIGHTLY_API_KEY
        self.base_url = (base_url or settings.HIGHLIGHTLY_BASE_URL).rstrip("/")
        self.timeout = timeout

    def _key_configured(self) -> bool:
        return bool(self.api_key) and self.api_key.strip() not in _PLACEHOLDER_KEYS

    def _get_headers(self) -> Dict[str, str]:
        headers = {
            "x-rapidapi-key": self.api_key,
            "Content-Type": "application/json",
        }
        if "rapidapi" in self.base_url.lower():
            headers["x-rapidapi-host"] = "football-highlights-api.p.rapidapi.com"
        return headers

    @staticmethod
    def _extract_message(payload: Any, fallback: str) -> str:
        if isinstance(payload, dict):
            message = payload.get("message") or payload.get("error")
            if isinstance(message, str) and message.strip():
                return message
            if isinstance(message, dict):
                nested = message.get("message")
                if isinstance(nested, str) and nested.strip():
                    return nested
        return fallback

    def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        status_code = response.status_code
        try:
            payload = response.json()
        except ValueError:
            payload = None

        message = self._extract_message(
            payload,
            f"Highlightly API error ({status_code})",
        )

        if status_code == 429:
            raise HighlightlyRateLimitError(message, status_code=429, payload=payload)

        if status_code in (401, 403):
            lowered = message.lower()
            if "rate" in lowered or "quota" in lowered or "limit" in lowered:
                raise HighlightlyRateLimitError(message, status_code=429, payload=payload)
            raise HighlightlyAuthError(message, status_code=status_code, payload=payload)

        if status_code == 404:
            raise HighlightlyNotFoundError(message, status_code=404, payload=payload)

        if status_code < 200 or status_code >= 300:
            if "rate limit" in message.lower() or "quota" in message.lower():
                raise HighlightlyRateLimitError(message, status_code=429, payload=payload)
            raise HighlightlyError(message, status_code=status_code, payload=payload)

        if not isinstance(payload, dict):
            raise HighlightlyError(
                "Highlightly returned an invalid JSON response.",
                status_code=status_code,
            )
        return payload

    async def get(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self._key_configured():
            raise HighlightlyAuthError(
                "HIGHLIGHTLY_API_KEY is not configured",
                status_code=401,
            )

        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        clean_params = {
            key: value for key, value in (params or {}).items() if value is not None
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(
                    url,
                    headers=self._get_headers(),
                    params=clean_params,
                )
                return self._handle_response(response)
        except httpx.TimeoutException as err:
            logger.error("Timeout connecting to Highlightly: %s", err)
            raise HighlightlyTimeoutError(
                "Highlightly request timed out",
                status_code=504,
            ) from err
        except httpx.RequestError as err:
            logger.error("Network error calling Highlightly: %s", err)
            raise HighlightlyError(
                f"Network error connecting to Highlightly: {err}"
            ) from err
