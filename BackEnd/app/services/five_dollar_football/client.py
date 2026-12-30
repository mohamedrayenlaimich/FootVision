import logging
import threading
import time
from collections import deque
from typing import Any, Deque, Dict, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger("five_dollar_football.client")

FIVE_DOLLAR_HOURLY_QUOTA = 300
_QUOTA_WINDOW_SECONDS = 3600
_REQUEST_TIMESTAMPS: Deque[float] = deque()
_BLOCKED_UNTIL: Optional[float] = None
_QUOTA_LOCK = threading.Lock()

_PLACEHOLDER_KEYS = {
    "",
    "your_api_key_here",
    "your_five_dollar_football_api_key_here",
    "fb_live_your_key",
}


class FiveDollarFootballError(Exception):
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


class FiveDollarAuthError(FiveDollarFootballError):
    pass


class FiveDollarNotFoundError(FiveDollarFootballError):
    pass


class FiveDollarRateLimitError(FiveDollarFootballError):
    pass


class FiveDollarTimeoutError(FiveDollarFootballError):
    pass


def clear_five_dollar_quota_state() -> None:
    global _BLOCKED_UNTIL
    with _QUOTA_LOCK:
        _REQUEST_TIMESTAMPS.clear()
        _BLOCKED_UNTIL = None


def _parse_reset_epoch(raw: Optional[str]) -> Optional[float]:
    if not raw:
        return None
    try:
        value = float(raw.strip())
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    if value > 1_000_000_000:
        return value
    return time.time() + value


def _set_blocked_until(epoch: Optional[float]) -> None:
    global _BLOCKED_UNTIL
    if epoch is None:
        return
    with _QUOTA_LOCK:
        if _BLOCKED_UNTIL is None or epoch > _BLOCKED_UNTIL:
            _BLOCKED_UNTIL = epoch


def _prune_timestamps_locked(now: float) -> None:
    cutoff = now - _QUOTA_WINDOW_SECONDS
    while _REQUEST_TIMESTAMPS and _REQUEST_TIMESTAMPS[0] <= cutoff:
        _REQUEST_TIMESTAMPS.popleft()


def _reserve_quota() -> None:
    global _BLOCKED_UNTIL
    now_mono = time.monotonic()
    now_epoch = time.time()
    with _QUOTA_LOCK:
        if _BLOCKED_UNTIL is not None:
            if _BLOCKED_UNTIL > now_epoch:
                wait_seconds = max(1, int(_BLOCKED_UNTIL - now_epoch))
                raise FiveDollarRateLimitError(
                    f"5DollarFootballAPI rate limit active. Retry in {wait_seconds}s.",
                    status_code=429,
                )
            _BLOCKED_UNTIL = None
        _prune_timestamps_locked(now_mono)
        if len(_REQUEST_TIMESTAMPS) >= FIVE_DOLLAR_HOURLY_QUOTA:
            oldest = _REQUEST_TIMESTAMPS[0]
            wait_seconds = max(1, int(oldest + _QUOTA_WINDOW_SECONDS - now_mono))
            raise FiveDollarRateLimitError(
                "5DollarFootballAPI local hourly quota guard reached "
                f"({FIVE_DOLLAR_HOURLY_QUOTA} requests/hour). "
                f"Retry in {wait_seconds}s.",
                status_code=429,
            )
        _REQUEST_TIMESTAMPS.append(now_mono)


class FiveDollarFootballClient:
    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: float = 12.0,
    ):
        self.api_key = api_key or settings.FIVE_DOLLAR_FOOTBALL_API_KEY
        self.base_url = (base_url or settings.FIVE_DOLLAR_FOOTBALL_BASE_URL).rstrip("/")
        self.timeout = timeout

    def _key_configured(self) -> bool:
        return bool(self.api_key) and self.api_key.strip() not in _PLACEHOLDER_KEYS

    def _get_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _record_response_headers(self, response: httpx.Response) -> None:
        remaining_raw = response.headers.get("x-ratelimit-remaining")
        if remaining_raw is None:
            return
        try:
            remaining = int(float(remaining_raw))
        except (TypeError, ValueError):
            return
        if remaining <= 0:
            reset_epoch = _parse_reset_epoch(response.headers.get("x-ratelimit-reset"))
            _set_blocked_until(reset_epoch or (time.time() + 60))

    def _raise_for_error_payload(
        self,
        payload: Any,
        status_code: Optional[int],
    ) -> None:
        error: Dict[str, Any] = {}
        if isinstance(payload, dict):
            raw_error = payload.get("error")
            if isinstance(raw_error, dict):
                error = raw_error
        message = (
            str(error.get("message"))
            if error.get("message")
            else f"5DollarFootballAPI error ({status_code or 'unknown'})"
        )
        code = str(error.get("code") or error.get("type") or "").lower()
        if "rate" in code or "quota" in code or "limit" in code:
            raise FiveDollarRateLimitError(message, status_code=status_code or 429, payload=payload)
        if "auth" in code or "key" in code or "unauth" in code:
            raise FiveDollarAuthError(message, status_code=status_code or 401, payload=payload)
        if "not_found" in code:
            raise FiveDollarNotFoundError(message, status_code=status_code or 404, payload=payload)
        raise FiveDollarFootballError(message, status_code=status_code, payload=payload)

    def _handle_response(self, response: httpx.Response) -> Dict[str, Any]:
        status_code = response.status_code
        self._record_response_headers(response)

        try:
            payload = response.json()
        except ValueError:
            payload = None

        if status_code == 429:
            retry_after = response.headers.get("retry-after")
            try:
                retry_seconds = max(1, int(float(retry_after))) if retry_after else 60
            except (TypeError, ValueError):
                retry_seconds = 60
            _set_blocked_until(time.time() + retry_seconds)
            message = "5DollarFootballAPI rate limit exceeded"
            if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                message = payload["error"].get("message") or message
            raise FiveDollarRateLimitError(message, status_code=429, payload=payload)

        if status_code in (401, 403):
            message = "5DollarFootballAPI authentication failed"
            if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                message = payload["error"].get("message") or message
            raise FiveDollarAuthError(message, status_code=status_code, payload=payload)

        if status_code == 404:
            message = "5DollarFootballAPI resource not found"
            if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
                message = payload["error"].get("message") or message
            raise FiveDollarNotFoundError(message, status_code=status_code, payload=payload)

        if status_code < 200 or status_code >= 300:
            self._raise_for_error_payload(payload, status_code)
            raise FiveDollarFootballError(
                f"5DollarFootballAPI HTTP error {status_code}",
                status_code=status_code,
                payload=payload,
            )

        if not isinstance(payload, dict):
            raise FiveDollarFootballError(
                "5DollarFootballAPI returned an invalid JSON response.",
                status_code=status_code,
            )

        success = payload.get("success")
        if success in (0, False, "0") or (payload.get("error") and not success):
            self._raise_for_error_payload(payload, status_code)
        return payload

    async def get(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self._key_configured():
            raise FiveDollarAuthError(
                "FIVE_DOLLAR_FOOTBALL_API_KEY is not configured",
                status_code=401,
            )

        _reserve_quota()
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
            logger.error("Timeout connecting to 5DollarFootballAPI: %s", err)
            raise FiveDollarTimeoutError(
                "5DollarFootballAPI request timed out",
                status_code=504,
            ) from err
        except httpx.RequestError as err:
            logger.error("Network error calling 5DollarFootballAPI: %s", err)
            raise FiveDollarFootballError(
                f"Network error connecting to 5DollarFootballAPI: {err}"
            ) from err


FiveDollarClient = FiveDollarFootballClient
