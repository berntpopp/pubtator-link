"""Focused unit tests for C2 hardening: bounded caches and redirect/SSRF guard."""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from pubtator_link.api.client import PubTator3Client, PubTatorAPIError
from pubtator_link.config import APIConfig, TextProcessingConfig
from pubtator_link.models.discovery import ArticleIdConversionRecord, ArticleIdConversionResponse
from pubtator_link.services.literature_identifier_resolution import DoiPmidResolver
from pubtator_link.services.publication_metadata import NcbiPublicationMetadataClient


@pytest.mark.asyncio
async def test_esummary_cache_evicts_oldest_and_returns_deepcopy() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        ids = request.url.params["id"].split(",")
        calls.extend(ids)
        result: dict[str, Any] = {"uids": ids}
        for pmid in ids:
            result[pmid] = {"uid": pmid, "title": f"Paper {pmid}", "authors": [{"name": "Doe J"}]}
        return httpx.Response(200, json={"result": result})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    client = NcbiPublicationMetadataClient(http_client=http, cache_maxsize=2, cache_ttl=3600.0)
    try:
        first = await client.fetch_esummary(["1"])
        # Caller mutating the returned dict must NOT corrupt the cached entry.
        first["1"]["title"] = "MUTATED"
        first["1"]["authors"].append({"name": "Injected"})

        second = await client.fetch_esummary(["1"])
        assert second["1"]["title"] == "Paper 1"
        assert second["1"]["authors"] == [{"name": "Doe J"}]
        assert calls == ["1"]

        # Exceeding maxsize=2 must evict an older entry so re-fetching hits upstream.
        await client.fetch_esummary(["2"])
        await client.fetch_esummary(["3"])
        assert len(client._esummary_cache) == 2

        await client.fetch_esummary(["1"])
        assert calls == ["1", "2", "3", "1"]
    finally:
        await http.aclose()


@pytest.mark.asyncio
async def test_doi_resolver_cache_is_bounded_by_maxsize() -> None:
    calls: list[list[str]] = []

    class FakeDiscovery:
        async def map_article_ids(self, dois: list[str], *, source: str) -> Any:
            calls.append(list(dois))
            return ArticleIdConversionResponse(
                records=[
                    ArticleIdConversionRecord(
                        input_id=doi,
                        input_kind="doi",
                        status="resolved",
                        pmid=doi.rsplit("/", 1)[-1],
                    )
                    for doi in dois
                ]
            )

    resolver = DoiPmidResolver(discovery_service=FakeDiscovery(), cache_maxsize=2, cache_ttl=3600.0)
    await resolver.resolve(["10.1000/101"], max_ids=5)
    await resolver.resolve(["10.1000/102"], max_ids=5)
    # Cache hit on 101
    hit = await resolver.resolve(["10.1000/101"], max_ids=5)
    assert hit.cached_count == 1
    assert len(calls) == 2

    # Adding a third DOI evicts the least-recently-used entry (10.1000/102).
    await resolver.resolve(["10.1000/103"], max_ids=5)
    assert len(resolver._cache) == 2

    # 10.1000/102 was evicted, so resolving it queries upstream again.
    refetch = await resolver.resolve(["10.1000/102"], max_ids=5)
    assert refetch.cached_count == 0
    assert len(calls) == 4


def _redirect_test_client(transport: httpx.MockTransport) -> PubTator3Client:
    client = PubTator3Client(
        config=APIConfig(
            base_url="https://pubtator.example.test/api",
            timeout=5,
            rate_limit_per_second=1000,
        ),
        text_config=TextProcessingConfig(
            base_url="https://text.example.test",
            timeout=5,
        ),
    )
    # Keep the real event_hooks and max_redirects configured by PubTator3Client, swapping transport.
    client.client._transport = transport
    return client


@pytest.mark.asyncio
async def test_pubtator_client_allows_same_origin_https_redirect() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/search/"):
            return httpx.Response(
                302,
                headers={"Location": "https://pubtator.example.test/api/search/v2"},
            )
        return httpx.Response(200, json={"results": []})

    client = _redirect_test_client(httpx.MockTransport(handler))
    try:
        assert client.client.max_redirects == 5
        result = await client.search_publications("BRCA1")
        assert result == {"results": []}
    finally:
        await client.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "redirect_target",
    [
        "https://169.254.169.254/latest/meta-data/",
        "https://evil.example.net/steal",
        "http://pubtator.example.test/api/search/",
    ],
)
async def test_pubtator_client_blocks_disallowed_redirect_origins(redirect_target: str) -> None:
    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(f"{request.url.scheme}://{request.url.host}")
        return httpx.Response(302, headers={"Location": redirect_target})

    client = _redirect_test_client(httpx.MockTransport(handler))
    try:
        with pytest.raises(PubTatorAPIError) as exc_info:
            await client.search_publications("BRCA1")
        assert exc_info.value.terminal_reason == "disallowed_origin"
        assert seen_hosts == ["https://pubtator.example.test"]
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_pubtator_client_enforces_max_redirects_cap() -> None:
    hops = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal hops
        hops += 1
        return httpx.Response(
            302,
            headers={"Location": f"https://pubtator.example.test/api/hop/{hops}"},
        )

    client = _redirect_test_client(httpx.MockTransport(handler))
    try:
        with pytest.raises(PubTatorAPIError):
            await client.search_publications("BRCA1")
        # Initial request + 5 redirects = 6 responses before TooManyRedirects (retried 3x by GET policy)
        assert client.client.max_redirects == 5
    finally:
        await client.close()
