"""Azure Document Intelligence adapter for scanned pages (prebuilt-read model)."""

import asyncio

import httpx

from app.core.providers.base import ProviderError

API_VERSION = "2024-11-30"


class AzureOcrProvider:
    name = "azure"

    def __init__(
        self,
        endpoint: str,
        key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        poll_seconds: float = 1,
    ):
        self._endpoint = endpoint.rstrip("/")
        self._headers = {"Ocp-Apim-Subscription-Key": key}
        self._transport = transport
        self._poll_seconds = poll_seconds

    async def read_page(self, png: bytes) -> str:
        url = f"{self._endpoint}/documentintelligence/documentModels/prebuilt-read:analyze?api-version={API_VERSION}"
        try:
            async with httpx.AsyncClient(timeout=60, transport=self._transport) as client:
                started = await client.post(
                    url, content=png, headers={**self._headers, "Content-Type": "application/octet-stream"}
                )
                if started.status_code != 202:
                    raise ProviderError(f"azure refused the page ({started.status_code})")
                operation = started.headers["Operation-Location"]
                # The key goes only to the configured endpoint.
                if httpx.URL(operation).host != httpx.URL(self._endpoint).host:
                    raise ProviderError("azure returned an unexpected address", maybe_billed=True)
                for _ in range(60):
                    await asyncio.sleep(self._poll_seconds)
                    answer = await client.get(operation, headers=self._headers)
                    body = answer.json() if answer.status_code == 200 else {}
                    if body.get("status") == "succeeded":
                        return (body.get("analyzeResult") or {}).get("content") or ""
                    if body.get("status") == "failed":
                        raise ProviderError("azure could not read the page", maybe_billed=True)
        except httpx.HTTPError as exc:
            raise ProviderError("azure could not be reached", maybe_billed=True) from exc
        raise ProviderError("azure did not answer in time", maybe_billed=True)
