"""Optional Europe PMC open-access lookup helper."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, cast

import httpx
from pydantic import BaseModel

from pubtator_link.models.review_rerag import CoverageReason, ReviewPassageRow

DEFAULT_MAX_BYTES = 20 * 1024 * 1024


class EuropePmcLookupResult(BaseModel):
    available: bool
    pmcid: str | None = None
    doi: str | None = None
    license_or_access_hint: str | None = None
    full_text_url: str | None = None
    reason: str = "unknown"


@dataclass(frozen=True)
class EuropePmcPassageResult:
    passages: list[ReviewPassageRow]
    pmcid: str | None
    doi: str | None
    reason: str | None
    coverage_reason: CoverageReason
    license_or_access_hint: str | None = None


def europe_pmc_coverage_reason(reason: str | None) -> CoverageReason:
    if reason in {
        "pmc_not_open_access",
        "license_reuse_unavailable",
        "upstream_timeout",
        "upstream_404",
        "parser_unsupported",
    }:
        return cast(CoverageReason, reason)
    if reason == "not_found":
        return "pmc_not_open_access"
    return "parser_unsupported"


class EuropePmcPayloadError(Exception):
    """Europe PMC returned a body that is too large to use."""


class EuropePmcClient:
    """Exact-identifier lookups; ``http_client`` must be allowed to reach ``base_url``."""

    def __init__(
        self,
        *,
        http_client: httpx.AsyncClient,
        base_url: str,
        max_bytes: int = DEFAULT_MAX_BYTES,
        rate_limiter: Any | None = None,
        max_concurrency: int = 1,
    ) -> None:
        self.http_client = http_client
        self.base_url = base_url.rstrip("/")
        self.max_bytes = max_bytes
        self.rate_limiter = rate_limiter
        self._semaphore = asyncio.Semaphore(max_concurrency)

    async def close(self) -> None:
        await self.http_client.aclose()

    async def _get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        async with self._semaphore:
            if self.rate_limiter is not None:
                await self.rate_limiter.acquire()
            async with self.http_client.stream("GET", url, params=params) as response:
                parts: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > self.max_bytes:
                        raise EuropePmcPayloadError("Europe PMC response is too large.")
                    parts.append(chunk)
                headers = httpx.Headers(response.headers)
                headers.pop("content-encoding", None)
                headers.pop("content-length", None)
                return httpx.Response(
                    response.status_code,
                    headers=headers,
                    content=b"".join(parts),
                    request=response.request,
                )

    async def lookup_open_access_record(self, pmcid_or_pmid: str) -> EuropePmcLookupResult:
        # A bare number is a free-text query that also matches other articles.
        is_pmcid = pmcid_or_pmid.upper().startswith("PMC")
        query = f"PMCID:{pmcid_or_pmid}" if is_pmcid else f"EXT_ID:{pmcid_or_pmid} AND SRC:MED"
        response = await self._get(
            f"{self.base_url}/search",
            params={"query": query, "format": "json", "resultType": "core"},
        )
        if response.status_code == 404:
            return EuropePmcLookupResult(available=False, reason="upstream_404")
        response.raise_for_status()
        payload = response.json()
        id_field = "pmcid" if is_pmcid else "pmid"
        record = next(
            (
                item
                for item in payload.get("resultList", {}).get("result", [])
                if str(item.get(id_field, "")).upper() == pmcid_or_pmid.upper()
            ),
            None,
        )
        if record is None:
            return EuropePmcLookupResult(available=False, reason="not_found")
        pmcid = record.get("pmcid")
        if str(record.get("isOpenAccess", "")).upper() != "Y":
            return EuropePmcLookupResult(
                available=False,
                pmcid=pmcid,
                doi=record.get("doi"),
                reason="license_reuse_unavailable",
            )
        # The record's own URL list holds publisher HTML/PDF pages; only this endpoint is JATS.
        full_text_url = f"{self.base_url}/{pmcid}/fullTextXML" if pmcid else None
        return EuropePmcLookupResult(
            available=full_text_url is not None,
            pmcid=pmcid,
            doi=record.get("doi"),
            license_or_access_hint=record.get("license") or "open_access",
            full_text_url=full_text_url,
            reason="full_text_available" if full_text_url else "parser_unsupported",
        )

    async def fetch_full_text_xml(self, url: str) -> str:
        response = await self._get(url)
        response.raise_for_status()
        return response.text
