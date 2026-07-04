"""Polymarket API client — standalone, không phụ thuộc polybotantigravity."""

import asyncio
import logging
import socket
import time
from typing import Any, cast

import httpx

logger = logging.getLogger(__name__)

GAMMA_BASE = "https://gamma-api.polymarket.com"
CLOB_BASE = "https://clob.polymarket.com"

# DNS fallback khi local DNS lỗi
_DNS_FALLBACK: dict[str, str] = {
    "gamma-api.polymarket.com": "172.64.153.51",
    "clob.polymarket.com": "172.64.153.51",
}

_original_getaddrinfo = socket.getaddrinfo

def _patched_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return _original_getaddrinfo(host, *args, **kwargs)
    except socket.gaierror:
        if isinstance(host, str) and host in _DNS_FALLBACK:
            return _original_getaddrinfo(_DNS_FALLBACK[host], *args, **kwargs)
        raise

socket.getaddrinfo = _patched_getaddrinfo  # type: ignore[assignment]


class PolymarketClient:
    def __init__(self) -> None:
        self._sync_client = httpx.Client(timeout=30.0)

    def close(self) -> None:
        self._sync_client.close()

    def _sync_get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        for attempt in range(3):
            try:
                r = self._sync_client.get(url, params=params)
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429,) or e.response.status_code >= 500:
                    time.sleep(2 ** attempt)
                    continue
                raise
        raise RuntimeError(f"Failed after 3 retries: {url}")

    async def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, self._sync_get, url, params)

    def get_clob_book(self, token_id: str) -> dict | None:
        url = f"{CLOB_BASE}/book"
        for verify_ssl in [True, False]:
            try:
                r = httpx.get(url, params={"token_id": token_id}, timeout=10, verify=verify_ssl)
                r.raise_for_status()
                return r.json()
            except Exception:
                continue
        return None
