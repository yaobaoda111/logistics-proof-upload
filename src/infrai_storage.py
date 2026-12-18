import asyncio
import os
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import quote

import httpx


@dataclass(frozen=True)
class InfraiError(Exception):
    code: str
    detail: dict[str, Any]
    status_code: int

    def __str__(self) -> str:
        return f"{self.code}: {self.detail.get('message', 'request rejected')}"


class InfraiStorage:
    """Small REST client; no storage SDK is needed."""

    def __init__(self, api_key: str | None = None, base_url: str = "https://api.infrai.cc"):
        self.api_key = api_key or os.environ["INFRAI_API_KEY"]
        self.base_url = base_url.rstrip("/")

    async def _call(
        self,
        client: httpx.AsyncClient,
        method: str,
        path: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        for attempt in range(4):
            response = await client.request(
                method=method,
                url=f"{self.base_url}{path}",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
            envelope = response.json()
            if response.status_code == 429 and attempt < 3:
                await asyncio.sleep(self._retry_delay(response, attempt))
                continue
            if not envelope.get("ok"):
                error = envelope.get("error") or {}
                raise InfraiError(
                    code=str(error.get("code", "INFRAI_REQUEST_REJECTED")),
                    detail=error,
                    status_code=response.status_code,
                )
            return dict(envelope.get("data") or {})
        raise RuntimeError("retry loop ended unexpectedly")

    @staticmethod
    def _retry_delay(response: httpx.Response, attempt: int) -> float:
        header = response.headers.get("Retry-After")
        if header:
            try:
                return max(0.0, float(header))
            except ValueError:
                retry_at = parsedate_to_datetime(header)
                return max(0.0, retry_at.timestamp() - __import__("time").time())
        return float(2**attempt)

    async def create_bucket(self, name: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            return await self._call(
                client,
                method="POST",
                path="/v1/storage/bucket/create",
                body={"name": name},
            )

    async def presign_put(
        self,
        bucket: str,
        key: str,
        content_type: str,
        max_bytes: int,
        idempotency_key: str,
    ) -> dict[str, Any]:
        # REST equivalent of infrai.storage.object.presign; bucket and key stay in the URL.
        encoded_bucket = quote(bucket, safe="")
        encoded_key = quote(key, safe="")
        async with httpx.AsyncClient(timeout=10.0) as client:
            return await self._call(
                client,
                method="POST",
                path=f"/v1/storage/object/presign/{encoded_bucket}/{encoded_key}",
                body={
                    "op": "put",
                    "expires_seconds": 600,
                    "content_type": content_type,
                    "max_bytes": max_bytes,
                    "idempotency_key": idempotency_key,
                },
            )

