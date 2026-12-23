"""Regression tests for the 8.0.6 audit of the client, the queue and the review pipeline."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from pubtator_link.api.client import PubTator3Client, PubTatorAPIError
from pubtator_link.api.retry import RetryPolicy, call_with_retries
from pubtator_link.api.routes.dependencies import review as review_dependencies
from pubtator_link.config import ReviewReragConfig, review_rerag_config
from pubtator_link.models.review_rerag import IndexReviewEvidenceRequest, PreparationStatus
from pubtator_link.models.variants import VariantEvidenceRequest
from pubtator_link.repositories.review_rerag import PostgresReviewReragRepository
from pubtator_link.services.clinvar import parse_clinvar_summary
from pubtator_link.services.europe_pmc import EuropePmcClient, EuropePmcPayloadError
from pubtator_link.services.full_text_preparation import FullTextPreparationService
from pubtator_link.services.literature_providers import OpenAlexClient
from pubtator_link.services.research_session import ResearchSessionService
from pubtator_link.services.review_context.embeddings import OnnxEmbeddingProvider
from pubtator_link.services.review_indexing import ReviewIndexingService
from pubtator_link.services.review_preparation_queue import ReviewPreparationQueue
from pubtator_link.services.source_preflight import SourcePreflightService
from pubtator_link.services.variant_evidence import VariantEvidenceService

ABSTRACT = {
    "PubTator3": [
        {"id": "111", "pmid": 111, "passages": [{"infons": {"type": "abstract"}, "text": "Text."}]}
    ]
}
JSON_HEADERS = {"content-type": "application/json"}


def _config(**overrides: Any) -> ReviewReragConfig:
    values: dict[str, Any] = {
        "database_url": None,
        "prep_concurrency": 1,
        "document_timeout_seconds": 1,
        "source_timeout_seconds": 5,
        "pdf_max_bytes": 64,
        "text_max_bytes": 64,
        "allow_http_urls": False,
        "enable_docling": False,
    }
    return ReviewReragConfig(**{**values, **overrides})


# --- PubTator client ------------------------------------------------------------------


async def test_retry_after_beyond_the_policy_cap_is_not_slept_or_retried() -> None:
    sleeps: list[float] = []
    calls = 0

    async def send() -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "3600"})

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    response, metadata = await call_with_retries(send, policy=RetryPolicy(), sleep=fake_sleep)

    assert (response.status_code, calls, sleeps) == (429, 1, [])
    assert metadata.retry_after_ms == 3_600_000
    assert metadata.terminal_reason == "retry_exhausted"


async def _pubtator_client(handler: Any) -> PubTator3Client:
    client = PubTator3Client()
    await client.client.aclose()
    client.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


async def test_each_retry_takes_a_rate_limit_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("pubtator_link.api.retry.full_jitter_delay_ms", lambda *_: 0)
    statuses = [503, 503, 200]
    client = await _pubtator_client(
        lambda _req: httpx.Response(statuses.pop(0), json={"documents": []})
    )
    acquired = 0

    async def acquire() -> float:
        nonlocal acquired
        acquired += 1
        return 0.0

    monkeypatch.setattr(client.rate_limiter, "acquire", acquire)
    await client.export_publications(["1"])
    await client.close()

    assert acquired == 3


async def test_malformed_json_body_is_an_upstream_error() -> None:
    client = await _pubtator_client(
        lambda _req: httpx.Response(200, headers=JSON_HEADERS, content=b"{truncated")
    )
    with pytest.raises(PubTatorAPIError) as caught:
        await client.export_publications(["1"])
    await client.close()

    assert "truncated" not in str(caught.value)


# --- source preflight and preparation -------------------------------------------------


def _pubtator_missing(request: httpx.Request) -> httpx.Response:
    """What PubTator answers for ids it does not hold (checked live, 2026-12-23)."""
    if "pmc_export" in request.url.path or request.url.params.get("pmids") == "999":
        return httpx.Response(400, json={"detail": "Could not retrieve publications"})
    return httpx.Response(200, json=ABSTRACT)


async def _pmcid(_pmid: str) -> dict[str, str]:
    return {"pmcid": "PMC1", "id_resolution_status": "resolved"}


async def test_preflight_of_ids_pubtator_lacks_uses_the_real_client_error() -> None:
    client = await _pubtator_client(_pubtator_missing)
    service = SourcePreflightService.from_pubtator_client(client, id_converter=_pmcid)
    held, unknown = await service.preflight_pmids(["111", "999"])
    await client.close()

    assert held.expected_coverage == "abstract_only"
    assert held.resolver_attempts[0].terminal_reason == "not_retrievable"
    assert unknown.expected_coverage == "unknown"


class _PrepRepository:
    def __init__(self) -> None:
        self.attempts: list[tuple[str, str]] = []

    async def record_retrieval_attempt(
        self, _review: str, _source: str, kind: str, status: str, **_: Any
    ) -> None:
        self.attempts.append((kind, status))

    async def upsert_passages(self, _passages: Any) -> None:
        return None


class _AbstractOnlyClient:
    async def export_publications(self, _pmids: Any, *, full: bool, **_: Any) -> dict[str, Any]:
        return {"PubTator3": []} if full else ABSTRACT


class _Broken:
    async def preflight_pmids(self, _pmids: list[str]) -> Any:
        raise httpx.ConnectError("down")

    async def lookup_open_access_record(self, _identifier: str) -> Any:
        raise httpx.ConnectError("down")


async def test_optional_sources_that_fail_still_leave_the_abstract() -> None:
    repository = _PrepRepository()
    service = FullTextPreparationService(
        config=_config(enable_europe_pmc_fallback=True),
        repository=repository,  # type: ignore[arg-type]
        pubtator_client=_AbstractOnlyClient(),
        source_preflight_service=_Broken(),
        europe_pmc_client=_Broken(),
    )

    assert await service.prepare_pmid("review-1", "111") == "complete"
    assert repository.attempts == [
        ("pubtator_full_bioc", "not_available"),
        ("europe_pmc_jats", "not_available"),
        ("pubtator_abstract", "success"),
    ]


async def test_preflight_survives_a_europe_pmc_outage() -> None:
    async def abstract(_pmid: str) -> bool:
        return True

    service = SourcePreflightService(
        pubtator_abstract_available=abstract, europe_pmc_client=_Broken()
    )
    [hint] = await service.preflight_pmids(["111"])
    assert hint.expected_coverage == "abstract_only"


# --- Europe PMC -----------------------------------------------------------------------


async def test_europe_pmc_client_may_reach_its_own_origin_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    enabled = ReviewReragConfig(
        **{**review_rerag_config.__dict__, "enable_europe_pmc_fallback": True}
    )
    monkeypatch.setattr(review_dependencies, "review_rerag_config", enabled)
    client = review_dependencies._build_europe_pmc_client()
    assert client is not None
    [guard] = client.http_client.event_hooks["request"]
    await guard(httpx.Request("GET", f"{enabled.europe_pmc_base_url}/search"))
    with pytest.raises(Exception, match="disallowed origin"):
        await guard(httpx.Request("GET", "https://elsewhere.example/full.xml"))
    await client.close()
    assert client.http_client.is_closed


async def test_europe_pmc_lookup_never_returns_another_article() -> None:
    queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        queries.append(request.url.params["query"])
        other = {"pmid": "222", "pmcid": "PMC222", "isOpenAccess": "Y"}
        mine = {
            "pmid": "111",
            "pmcid": "PMC111",
            "isOpenAccess": "Y",
            "fullTextUrlList": {"fullTextUrl": [{"url": "https://publisher.example/x.pdf"}]},
        }
        return httpx.Response(200, json={"resultList": {"result": [other, mine]}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        client = EuropePmcClient(http_client=http_client, base_url="https://example.org")
        found = await client.lookup_open_access_record("111")
        missing = await client.lookup_open_access_record("333")

    assert queries == ["EXT_ID:111 AND SRC:MED", "EXT_ID:333 AND SRC:MED"]
    assert found.pmcid == "PMC111"
    assert found.full_text_url == "https://example.org/PMC111/fullTextXML"
    assert (missing.available, missing.reason) == (False, "not_found")


async def test_europe_pmc_body_is_capped() -> None:
    transport = httpx.MockTransport(lambda _req: httpx.Response(200, content=b"x" * 11))
    async with httpx.AsyncClient(transport=transport) as http_client:
        client = EuropePmcClient(
            http_client=http_client, base_url="https://example.org", max_bytes=10
        )
        with pytest.raises(EuropePmcPayloadError):
            await client.fetch_full_text_xml("https://example.org/PMC1/fullTextXML")


# --- preparation queue ----------------------------------------------------------------


class _QueueRepository:
    def __init__(self) -> None:
        self.claim_errors: list[Exception] = []
        self.finish_errors: list[Exception] = []
        self.finished: list[tuple[str, str]] = []

    async def enqueue_preparation_job(self, *_: str) -> str:
        await asyncio.sleep(0.01)
        return "newly_queued"

    async def mark_running_jobs_failed_on_startup(self) -> int:
        return 0

    async def list_preparation_jobs_by_status(self, _status: str) -> list[Any]:
        return []

    async def claim_preparation_job(self, **_: str) -> bool:
        if self.claim_errors:
            raise self.claim_errors.pop(0)
        return True

    async def mark_job_finished(self, *, source_id: str, status: str, **_: Any) -> None:
        if self.finish_errors:
            raise self.finish_errors.pop(0)
        self.finished.append((source_id, status))

    async def record_retrieval_attempt(self, *_: Any, **__: Any) -> None:
        raise ConnectionError("database down")


class _Preparation:
    async def prepare_pmid(self, _review: str, pmid: str) -> str:
        if pmid == "666":
            raise RuntimeError("boom")
        if pmid == "777":
            raise TimeoutError
        return "complete"


def _queue(repository: _QueueRepository) -> ReviewPreparationQueue:
    queue = ReviewPreparationQueue(
        config=_config(),
        repository=repository,  # type: ignore[arg-type]
        preparation=_Preparation(),  # type: ignore[arg-type]
    )
    queue._claim_retry_delay_seconds = 0
    return queue


@pytest.mark.parametrize("bad_pmid", ["666", "777"])
async def test_worker_survives_a_database_outage_while_recording_a_failure(bad_pmid: str) -> None:
    repository = _QueueRepository()
    repository.finish_errors = [ConnectionError("down"), ConnectionError("down")]
    queue = _queue(repository)
    await queue.start()
    try:
        await queue.enqueue_pmid("r", bad_pmid)
        await queue.enqueue_pmid("r", "1")
        await asyncio.wait_for(queue._queue.join(), timeout=2)
    finally:
        await queue.stop()

    assert repository.finished == [(f"PMID:{bad_pmid}", "failed"), ("PMID:1", "complete")]


async def test_claim_timeout_requeues_the_job() -> None:
    repository = _QueueRepository()
    repository.claim_errors = [TimeoutError()]  # what a saturated pool raises
    queue = _queue(repository)
    await queue.start()
    try:
        await queue.enqueue_pmid("r", "1")
        await asyncio.wait_for(queue._queue.join(), timeout=2)
    finally:
        await queue.stop()

    assert repository.finished == [("PMID:1", "complete")]


async def test_cancelled_enqueue_still_reaches_the_worker_queue() -> None:
    queue = _queue(_QueueRepository())
    caller = asyncio.create_task(queue.enqueue_pmid("r", "1"))
    await asyncio.sleep(0.001)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    await queue.stop()

    assert queue._queue.qsize() == 1


# --- indexing, sessions, neighbours ---------------------------------------------------


class _FailedRepository:
    async def preparation_job_statuses(self, *_: Any) -> dict[str, str]:
        return {}

    async def preparation_status(self, *_: Any, **__: Any) -> PreparationStatus:
        return PreparationStatus(failed=1)

    async def list_review_sources(self, *_: Any, **__: Any) -> list[Any]:
        return [SimpleNamespace(pmid="1", job_status="failed", passage_count=0, coverage="unknown")]


class _NoopQueue:
    async def enqueue_pmid(self, *_: str) -> str:
        return "newly_queued"


async def test_wait_returns_once_no_job_can_change_the_status() -> None:
    service = ReviewIndexingService(
        repository=_FailedRepository(),  # type: ignore[arg-type]
        queue=_NoopQueue(),  # type: ignore[arg-type]
    )
    response = await asyncio.wait_for(
        service.index_review_evidence(
            "r", IndexReviewEvidenceRequest(pmids=["1"], wait_for_completion=True)
        ),
        timeout=1,
    )
    assert response.timed_out is False
    assert response.preparation_status.failed == 1


async def test_session_candidate_of_a_failed_job_is_not_reported_as_queued() -> None:
    service = ResearchSessionService(
        repository=None,
        search_provider=None,  # type: ignore[arg-type]
        preflight_service=None,
        queue=SimpleNamespace(repository=_FailedRepository()),
    )
    candidate = SimpleNamespace(pmid="1", status="queued")
    manifest = SimpleNamespace(session_id="s", candidates=[candidate])
    await service._reconcile_candidate_statuses("r", manifest)
    assert candidate.status == "failed"


def _row(section: str, index: int) -> dict[str, Any]:
    passage_id = f"PMID:1:{section}:{index}"
    empty = dict.fromkeys(["pmcid", "doi", "url", "heading_path", "page"])
    return {
        **empty,
        "passage_id": passage_id,
        "review_id": "r",
        "source_id": "PMID:1",
        "source_kind": "pubtator_full_bioc",
        "pmid": "1",
        "section": section,
        "text": passage_id,
        "entity_ids": [],
        "relation_types": [],
        "screening_status": "candidate",
        "source_metadata": {},
        "lexical_rank": 0,
    }


async def test_neighbours_follow_document_order() -> None:
    document = [_row("intro", 8), _row("results", 9), _row("results", 10), _row("discuss", 11)]
    connection = SimpleNamespace()

    async def fetchrow(*_: Any) -> Any:
        return document[1]

    async def fetch(*_: Any) -> Any:
        return sorted(document, key=lambda row: row["passage_id"])  # what text order returns

    connection.fetchrow, connection.fetch = fetchrow, fetch

    class _Acquire:
        async def __aenter__(self) -> Any:
            return connection

        async def __aexit__(self, *_: Any) -> None:
            return None

    repository = PostgresReviewReragRepository(SimpleNamespace(acquire=lambda **_: _Acquire()))
    rows = await repository.neighboring_passages("r", "PMID:1:results:9", 1, 1, False)
    assert [row.passage_id.rpartition(":")[2] for row in rows] == ["8", "9", "10"]


# --- literature providers --------------------------------------------------------------


async def test_openalex_cited_by_keeps_the_citation_filter() -> None:
    urls: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        urls.append(request.url)
        if request.url.path == "/works":
            return httpx.Response(200, json={"results": []})
        cited_by = "https://api.openalex.org/works?filter=cites:W1"
        return httpx.Response(200, json={"id": "W1", "cited_by_api_url": cited_by})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        await OpenAlexClient(http_client=http_client).get_cited_by("10.1/x", limit=7)

    assert dict(urls[-1].params) == {"filter": "cites:W1", "per-page": "7"}


async def test_pubtator_outage_keeps_the_clinvar_records() -> None:
    record = parse_clinvar_summary({"uid": "17661", "title": "NM_007294.4:c.181T>G"})

    class _ClinVar:
        def __init__(self, records: list[Any]) -> None:
            self.records = records

        async def lookup(self, **_: Any) -> list[Any]:
            return self.records

    class _PubTator:
        async def search_publications(self, **_: Any) -> Any:
            raise PubTatorAPIError("down", status_code=503)

    request = VariantEvidenceRequest(gene="BRCA1", variant="c.181T>G")
    response = await VariantEvidenceService(
        clinvar=_ClinVar([record]),  # type: ignore[arg-type]
        pubtator_client=_PubTator(),
    ).lookup(request)
    assert [v.variation_id for v in response.normalized_variants] == ["17661"]
    assert "PubTator unavailable; returning ClinVar records only." in response.warnings

    with pytest.raises(PubTatorAPIError):  # nothing to return: still an error
        await VariantEvidenceService(
            clinvar=_ClinVar([]),  # type: ignore[arg-type]
            pubtator_client=_PubTator(),
        ).lookup(request)


# --- embeddings -----------------------------------------------------------------------


def test_embedding_tokenizer_truncates_and_pads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Runs without the baked model, so a tokenizers API break fails in every CI job."""
    ort = pytest.importorskip("onnxruntime")
    np = pytest.importorskip("numpy")
    pytest.importorskip("tokenizers")
    (tmp_path / "model.onnx").write_bytes(b"")
    (tmp_path / "tokenizer.json").write_text(
        json.dumps(
            {
                "version": "1.0",
                "truncation": None,
                "padding": None,
                "added_tokens": [],
                "normalizer": None,
                "pre_tokenizer": {"type": "Whitespace"},
                "post_processor": None,
                "decoder": None,
                "model": {
                    "type": "WordLevel",
                    "vocab": {"[PAD]": 0, "a": 1, "[UNK]": 2},
                    "unk_token": "[UNK]",
                },
            }
        ),
        encoding="utf-8",
    )
    seen: list[dict[str, Any]] = []

    class _Session:
        def __init__(self, *_: Any, **__: Any) -> None: ...

        def get_inputs(self) -> list[Any]:
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]

        def run(self, _names: Any, feeds: dict[str, Any]) -> list[Any]:
            seen.append(feeds)
            return [np.ones((*feeds["input_ids"].shape, 2))]

    monkeypatch.setattr(ort, "InferenceSession", _Session)
    provider = OnnxEmbeddingProvider(model_dir=str(tmp_path), model_name="m", dim=2, max_length=4)
    vectors = asyncio.run(provider.embed_passages(["a a a a a a", "a"]))

    assert [len(vector) for vector in vectors] == [2, 2]
    assert seen[0]["input_ids"].tolist() == [[1, 1, 1, 1], [1, 0, 0, 0]]
    assert seen[0]["attention_mask"].tolist() == [[1, 1, 1, 1], [1, 0, 0, 0]]
