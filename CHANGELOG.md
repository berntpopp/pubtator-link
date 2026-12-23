# Changelog

## [Unreleased]

## [8.0.6] - 2026-12-23

### Fixed

- Citation graph: OpenAlex "cited by" results list the papers that cite the article. The citation filter was lost from the request, so unrelated, highly cited works were returned as citing papers.
- Review preparation: a database error while recording a failure no longer ends a worker for good; a claim that times out is retried instead of leaving the job `queued` forever; a client that disconnects while queueing no longer strands its job.
- Source preflight: one PMID or PMCID unknown to PubTator no longer fails the whole batch.
- Preparation: a failing coverage hint or Europe PMC lookup falls back to the abstract instead of failing the job.
- Europe PMC fallback (opt-in): it uses its own HTTP client (every request was refused by the PubTator origin guard), honours its rate, concurrency and size limits, and accepts only the record of the requested article.
- PubTator client: retries take a rate-limit token, a `Retry-After` above 10 s ends the retries instead of blocking the call for that long, and malformed JSON is reported as an upstream error.
- `index_review_evidence` stops waiting once no job is queued or running, instead of running into its timeout after a failed job.
- Neighbouring passages follow document order; text order put passage 10 before passage 2.
- Research sessions report a candidate as `failed` when its job failed, not as `queued`.
- Variant evidence keeps its ClinVar records when PubTator is unavailable.

### Changed

- Support `tokenizers` 1.x in the optional embeddings runtime; refresh `uv.lock` and the CodeQL action pins.

## [8.0.5] - 2026-12-07

### Security

- Upgrade `filelock` to `4.3.3` (runtime security fix).

### Changed

- Update locked runtime dependencies (including `gunicorn` `27.0.1`, `fastapi` `0.165.1`, `fastmcp` `4.2.6`, `httpx` `0.29.0`, `onnxruntime` `1.32.0`), pin `container-release.yml` to `genefoundry-router` `v0.16.2`, tighten workflow permissions to least privilege, and update GitHub Action pins.

## [8.0.4] - 2026-12-03

### Fixed

- Route logging `StreamHandler` output to `sys.stderr` instead of `sys.stdout` to prevent corrupting stdio JSON-RPC MCP streams.

## [8.0.3] - 2026-12-03

### Security & Reliability

- Bounded same-origin HTTPS redirects (`max_redirects=5` with an origin guard hook) on `PubTator3Client`, and switched `SafeUrlFetcher` DNS resolution to non-blocking `loop.getaddrinfo`.
- Bounded memory usage in `InboundRateLimitMiddleware` (LRU client cap + periodic stale pruning) and added `TTLCache` bounds to `DoiPmidResolver` and `NcbiPublicationMetadataClient`.
- Standardized default upstream `httpx.AsyncClient` connection limits/timeouts across NCBI discovery, metadata, and ClinVar services, and ensured `ClinVarService.close()` runs on shutdown/error.

### Changed

- Updated `python:3.14-slim` base image digest and pinned container `app` UID/GID to `999:999` in `docker/Dockerfile`; removed `user: root` from `docker/docker-compose.dev.yml`.
- Removed unused runtime dependencies (`orjson`, `beautifulsoup4`, `lxml`).
- Updated vendored conformance checks for RFC 3339 UTC-Z timestamps, split CI static checks (`lint-all`) from coverage runs, added workflow timeouts and `container-release.yml` concurrency guard, and removed legacy `release.yml`.

## [8.0.2] - 2026-11-26

### Fixed

- The README now names every tool that declares `readOnlyHint: false` (GTS-CORE-RO-01): a
  "Tools that write" list gives the state each `lean`/`full` write tool changes, and a unit
  test fails if a write tool registered in the `full` profile is missing from the README.

## [8.0.1] - 2026-11-26

### Fixed

- `index_review_evidence` could not requeue a failed source: the requeue wrote
  `review_preparation_jobs.updated_at`, a column the table does not have, so every retry of a
  failed PMID answered `upstream_unavailable`. It now resets `queued_at`.
- `generate_topic_literature_map` no longer copies the caller's free-text `query` into
  `_meta.next_commands`; the follow-up calls replay the resolved seed PMIDs. In the write
  profiles, `find_review_corpus` no longer echoes `question` into its `get_review_context_batch`
  hint (GTS-CORE-TXT-04).
- The development Compose stack allows the server 1536M: indexing one full-text paper peaked near
  900 MiB with two workers, and the 512M limit OOM-killed them.

## [8.0.0] - 2026-11-26

### Changed

- **Breaking (MCP tool names):** six tools are renamed to canonical verbs of the Tool-Naming
  Standard v1.1 (#297). The old names are removed, with no aliases:

  | Old name | New name |
  |---|---|
  | `suggest_corpus` | `find_review_corpus` |
  | `convert_article_ids` | `map_article_ids` |
  | `build_topic_literature_map` | `generate_topic_literature_map` |
  | `estimate_publication_context` | `compute_publication_context` |
  | `inspect_review_index` | `get_review_index_status` |
  | `preflight_review_sources` | `get_review_source_coverage` |

  Migration: call the new name with the same arguments. Descriptions, `workflow_help` steps,
  `next_commands` and REST `operation_id`s use the new names. The six entries leave the
  action-verb exemption list.
- Tool descriptions and argument docs are shorter (Tool-Surface Budget Standard v1); meaning,
  units and formats are unchanged.

## [7.11.0] - 2026-11-26

### Fixed

- `get_text_annotation_results` returned `upstream_unavailable` for every session (#295).
  The upstream `retrieve.cgi` answers HTTP 400 (documented: 404) until a job is finished and
  then returns PubTator-format text, not JSON. A not-ready answer is now `status: "processing"`
  (an unknown session cannot be told apart from a pending one), and a finished job is parsed
  into `original_text` and `annotations`. Results can take minutes. The REST results route
  gets the same fix.
- `get_evidence_certainty` answered `internal` or `upstream_unavailable` for an unknown
  certainty id; it now answers `not_found`. Its example is a UUID, the form of a stored id.
- The `not_found` and `invalid_input` errors of `get_research_session_status` carry
  `retryable`.

### Changed

- **Breaking (MCP surface):** `get_text_annotation_results` is no longer listed in the
  `readonly` profile (#295). A session id only comes from `submit_text_annotation`, which is a
  `full`-profile tool, so the results tool is listed where a session can be created.
- **Breaking (MCP wire shape):** the prose of stored review passages is now a
  Response-Envelope v1.1 `untrusted_text` object, as publication passages already are: the
  `text` and `tail_preview` of every passage (and the `text` of its `quote`) returned by
  `get_review_context`, `get_review_context_batch`, `get_review_passages_by_id`,
  `get_neighboring_review_passages` and `inspect_review_index`, and the `quote` of each
  `get_review_audit_trail` item. Read the prose from `.text`.
  It is applied once, at the egress every tool shares. The REST API keeps its shapes.
- `get_variant_evidence` rejects a gene given as an HGNC, Ensembl or NCBI Gene id with
  `invalid_input`, `field`, `allowed_values` and a ready-to-send HGNC converter call in
  `_meta.next_commands`, instead of searching the identifier as text.
- `search_literature` and `search_guidelines` report `_meta.pagination` (`total_count`,
  `has_more`, `next_cursor`, `next_page`, `next_offset`). They page by `page`/`offset`, so
  `next_cursor` is always null.

## [7.10.0] - 2026-11-26

### Changed

- **Breaking (MCP wire shape):** upstream prose that three tools returned as plain strings is
  now a Response-Envelope v1.1 `untrusted_text` object (`kind`, `text`, `provenance`,
  `raw_sha256`), built by the same `fence_untrusted_text` helper as passage text (#293). Read
  the prose from `.text`. The REST API keeps its shapes.

  | Tool | Field |
  |---|---|
  | `get_variant_evidence` | `result.literature[].snippet` |
  | `get_publication_annotations`, `get_pmc_annotations` | `result.documents[].passages[].text`, `...passages[].infons.license`, `...passages[].infons.xml`; with `format='biocxml'` the document `content`; with `format='pubtator'` the `sections` values |

- `get_publication_metadata` `results[].bibtex` stays a string: the server renders it from the
  structured citation fields of the same record, so it is structured data, not upstream prose.

## [7.9.0] - 2026-11-26

### Changed

- **Breaking (MCP wire shape):** every data tool's successful result now carries its payload
  under `results` (array) or `result` (object), as Response-Envelope v1 section 1 and the
  envelope JSON Schema v1.2.0 require (#289). The domain alias is renamed once, at the egress
  every tool shares; keys beside it are unchanged. The REST API and the MCP resources keep
  their shapes. Old key -> new key:

  | Tool | Old key | New key |
  |---|---|---|
  | `search_biomedical_entities` | `matches` | `results` |
  | `find_entity_relations` | `related_entities` | `results` |
  | `suggest_corpus` | `candidates` | `results` |
  | `convert_article_ids` | `records` | `results` |
  | `get_mesh` | `descriptors` | `results` |
  | `get_citation` | `records` | `results` |
  | `find_related_articles` | `related_articles` | `results` |
  | `get_publication_passages` | `passages` | `results` |
  | `get_publication_metadata` | `metadata` | `results` |
  | `find_related_evidence_candidates` | `candidates` | `results` |
  | `list_review_indexes` | `indexes` | `results` |
  | `list_evidence_certainty` | `records` | `results` |
  | `preflight_review_sources` | `coverage_hints` | `results` |
  | `list_research_sessions` | `sessions` | `results` |
  | `get_review_passages_by_id` | `passages` | `results` |
  | `get_neighboring_review_passages` | `passages` | `results` |
  | `get_review_audit_trail` | `items` | `results` |
  | `get_publication_annotations` | `export_data` | `result` |
  | `get_pmc_annotations` | `export_data` | `result` |
  | `get_review_index_summary` | `index` | `result` |
  | `add_evidence_certainty` | `record` | `result` |
  | `get_evidence_certainty` | `record` | `result` |
  | `stage_research_session` | `manifest` | `result` |
  | `get_research_session_status` | `manifest` | `result` |
  | `get_review_context` | `context_pack` | `result` |
  | `get_review_context_batch` | `merged_context_pack` | `result` |

  `get_review_context_batch` keeps its per-query `results` beside `result` in `full` mode.
  Tools without one primary payload now nest their whole payload under `result` (every former
  top-level key `x` is `result.x`; `resolved_from` stays at the top level):
  `get_variant_evidence`, `build_topic_literature_map`, `get_publication_citation_graph`,
  `estimate_publication_context`, `submit_text_annotation`, `get_text_annotation_results`,
  `index_review_evidence`, `inspect_review_index`, `ground_question`, `review_quickstart`,
  `export_review_audit_bundle`, `record_review_context`.
  `search_literature` and `search_guidelines` already returned `results` and are unchanged.
  The ops tools (`get_server_capabilities`, `workflow_help`, `diagnostics`) are unchanged.
- The capabilities `output_cheatsheet` and the MCP connection guide name the new paths
  (`result.passages[]`, `result.citation_map`, `result.review_id`, `results[]`).

### Fixed

- `_meta.retrieved_at` of a review-index result is the oldest fetch of the passages the result
  returns, not of the whole index. A result that returns no passage (an index summary, a
  status) still takes the oldest passage of the index.
- The DOI-to-PMID resolution cache keeps the fetch time of each entry, so a cache hit is dated
  by the original lookup, not by the call.

### Tests

- Every data tool is run through the MCP egress with its real payload (tool body, service
  adapter and response models; recorded PubTator3 fixtures behind them), with `include_meta` on
  and off, and validated against the vendored envelope JSON Schema v1.2.0.

## [7.8.0] - 2026-11-26

### Added

- Response-Envelope v1.2 provenance: every successful result that carries upstream data has
  `_meta.source` (`pubtator`; `ncbi` for the E-utilities tools), `_meta.data_version` (`live`)
  and `_meta.retrieved_at` (UTC). `retrieved_at` is the oldest fetch behind the result: the
  start of the call, the fetch that filled a publication or E-summary cache entry served now,
  or the oldest stored passage of the review index that was read.
- `_meta.request_id` and `_meta.elapsed_ms` on every result, success and error
  (Response-Envelope v1, section 4).

### Fixed

- `include_meta=false` no longer removes the required `_meta` fields. It drops the optional
  orientation content (`next_commands`, diagnostics, ranking detail) and keeps `request_id`,
  `elapsed_ms`, `source`, `data_version` and `retrieved_at` (#288). The fields are stamped
  once, at the egress every tool shares.

### Tests

- Every registered tool is run through the MCP egress with `include_meta` on and off, and its
  `_meta` is checked against the published envelope JSON Schema v1.2.0, vendored with a pinned
  SHA-256 (`tests/conformance/envelope-v1.2.schema.json`). The tool payload in that test is
  canned; `search_literature` is validated with its real payload. Re-vendored the behaviour gate.

## [7.7.4] - 2026-11-21

### Fixed

- The REST `/api/search/` route and the research-session search now page year ranges with
  the same shared PubTator3 year-facet paging as `search_literature`, instead of trimming the
  newest page (often to nothing) (#281).
- A year-range page that can hide matches is never a bare empty success: when the year
  facet hit PubTator3's 100-year cap, the range is too deep to page to, or no facet/date
  order is available, the response carries a warning, `total_results_is_lower_bound`, and a
  `next_year_filter` exact-year search, which `search_literature` leads `_meta.next_commands`
  with. Search responses now also surface their `warnings`.

## [7.7.3] - 2026-11-21

### Fixed

- `search_literature` plain `text_hl` no longer leaks PubTator3 entity-tag payloads
  (`|SUB|V|61|F;CorrespondingGene:...`), including upstream tmVar normalisations that name a
  different residue than the text (`p.V61F` for V617F); `get_variant_evidence` snippets are
  plainified the same way (#280).
- `search_literature` year ranges (`year_max`, `year_min`+`year_max`) are paged through with
  PubTator3's year facets instead of being trimmed from the newest page: the first page holds
  matches and `total_results` counts the whole range, not `0` (#281).
- `get_publication_passages` marks PMIDs whose passages `max_chars` cut as
  `truncated_for_budget` (listed in `truncated_for_budget_pmids`, with a warning) instead of
  `title_only_metadata`, and no longer lists them as failed (#282).
- `search_literature` `filters` accepts the object form (e.g. `{"type":["Retracted
  Publication"]}`; `Retracted Publication` added to the publication-type vocabulary), and a
  malformed value is rejected as `invalid_input` instead of being ignored with a warning (#282).

## [7.7.2] - 2026-11-19

### Fixed

- `get_pmc_annotations` no longer returns `not_found` for every PMCID: the PMC export model dropped BioC `passages`, so full-text articles looked empty; the review source preflight likewise read `documents` instead of the live `PubTator3` key and never saw PMC full text.

## [7.7.1] - 2026-11-19

### Fixed

- The NCBI E-utilities limit (3 req/s, 10 with `NCBI_API_KEY`) is now shared by all Gunicorn
  workers in the container through an fcntl-locked state file in `/tmp`, instead of applying
  per worker (4 workers could reach 4x NCBI's per-key limit). Falls back to the per-process
  bucket with a warning when the file cannot be opened.

## [7.7.0] - 2026-11-19

### Added

- `NCBI_API_KEY`: optional NCBI API key sent as `api_key` on every E-utilities and PMC
  ID-converter request (PubMed metadata, discovery, MeSH, ClinVar, PMCID/DOI conversion), passed
  through by `docker/docker-compose.npm.yml`; `/health` reports `has_api_key` (never the value).
  These calls now share one
  process-wide token bucket at NCBI's documented rate, 3 requests/s without a key and 10/s
  with one; 429s keep honouring `Retry-After`. The key is scrubbed from every log line,
  including httpx's request-URL log (#275).

### Changed

- The inbound rate limiter default rises from 120 to 1200 requests/min per client IP.
  Behind genefoundry-router every user shares the router's IP, so 120/min throttled all
  users together; the router now limits per account (#275).

## [7.6.0] - 2026-11-19

### Added

- The PMID-taking entry-point tools (`get_publication_passages`, `get_publication_annotations`,
  `get_publication_metadata`, `estimate_publication_context`, `build_topic_literature_map`,
  `get_publication_citation_graph`, `find_related_evidence_candidates`, `find_related_articles`)
  also accept a PMCID or DOI. It is shape-validated, converted through the existing NCBI ID
  converter (bounded in-process cache) and echoed as top-level
  `resolved_from: {input, form, resolved_to}` (a list for `pmids`). An ID that does not
  convert keeps the field-named `invalid_input` pointing at `convert_article_ids`
  (genefoundry-router #319).

## [7.5.4] - 2026-11-19

- `search_literature` description lead names biomedical literature (PubMed articles) again, restoring its search ranking.

## [7.5.3] - 2026-11-19

- Tool descriptions lead with what each tool returns (D1, Tool-Schema Documentation v1.1).

## [7.5.2] - 2026-11-19

### Changed

- `get_publication_passages` description now leads with what it returns: citable passages
  of a PubMed/PMC article by PMID, including open-access PMC full text with figure captions
  and tables. The old lead ("compact citable publication passages") hid the full-text
  capability from rerankers that read only the first ~300 characters (#269).
- `search_literature` description now states what it returns (ranked articles with PMID,
  title, journal, year and citation). Guard test pins both leads inside the first 300
  characters.

## [7.5.1] - 2026-11-19

### Fixed

- A PMCID (e.g. `PMC3518823`) passed where PMIDs are expected is now rejected with an
  `invalid_input` that says "PMIDs only", sets `fallback_tool: convert_article_ids` and puts
  the exact conversion call in `_meta.next_commands` (#267). Applies to every tool that takes
  PMIDs.
- Guard test: `get_publication_passages` advertises the same `max_chars` maximum its request
  model enforces (the 60000-vs-50000 mismatch and the opaque error in #267 were already fixed
  in 7.2.0/7.3.1; `dropped` rows are already counts-only below `verbosity="full"`).

## [7.5.0] - 2026-11-18

### Fixed

- `search_literature` / `search_guidelines`: paging no longer skips hits. `limit` (default 5)
  cut each 10-hit PubTator3 page and `page=2` jumped to hit 11, so hits 6-10 of every page
  were unreachable (#265). A new `offset` parameter continues inside the current upstream
  page.
- `search_literature` / `search_guidelines`: `entity_ids` must look like `@TYPE_id` (e.g.
  `@GENE_BRCA1`); a malformed value is rejected with `invalid_input` instead of silently
  matching nothing (caught by the behaviour probe once responses gained `returned`).

### Added

- Search responses report `returned`, `has_more`, `next_page` and `next_offset`; when more
  hits exist, `_meta.next_commands` holds the exact call for the next unseen hit.

## [7.4.2] - 2026-11-18

### Fixed

- `get_publication_passages` / `estimate_publication_context`: requesting a full-text-only
  section (TABLE, FIG, RESULTS, ...) now fetches full text even without `full=true`. Before,
  `sections=["TABLE"]` fetched the abstract only and reported "No PubTator passages found",
  which a model read as "zero tables" (#263). A PMID without PMC open-access full text now
  gets the existing `full_text_not_available` reason. The tool description says `sections`
  selects full-text sections and that a table usually yields a caption and a body passage.

## [7.4.1] - 2026-11-18

### Security

- SDK 2 echoed an unknown JSON-RPC method name verbatim in the METHOD_NOT_FOUND error
  `data` (both protocol eras); a low-level middleware now strips it (fixed
  `-32601 Method not found`), and the log scrub covers the SDK 2 runner/dispatcher lines
  (`mcp.server.runner`) that echo the method.
- The resource/prompt protocol backstop raises `MCPError(INVALID_PARAMS)` instead of a plain
  exception (which SDK 2 sent as JSON-RPC code `0`), so callers get `-32602` again.

## [7.4.0] - 2026-11-18

### Changed

- Upgrade FastMCP 3.4 → 4.2.2 and MCP SDK 1.x → 2.x; supports the 2026-07-28 sessionless
  protocol era alongside the legacy handshake. The not-found guard's protocol backstop and the
  output-validation handler are ported to the SDK v2 handler registry (`get_request_handler` /
  `add_request_handler`); `mcp.types` usages move to snake_case; `exclude_args` (removed in
  FastMCP 4) is replaced by hiding the deprecated `prepare_mode` from the advertised schema.
- CORS `allow_headers` default adds `Mcp-Method` and `Mcp-Name` (sent by modern-era clients).
- `httpx2`/`httpcore2` (FastMCP 4's HTTP stack, used by the OAuth/JWKS clients) log at INFO
  like `httpx`.
- FastMCP 4 rejects templated-resource parameters containing NUL bytes, `..` or absolute paths
  before the resource body runs; the not-found guard answers those with its fixed message.

### Deploy notes

- `AUTH_MODE=oauth` (MultiAuth): FastMCP 4.1 qualifies each access token's `client_id` by the
  auth source that verified it (Keycloak JWT vs. router service token). Existing sessions and
  background tasks therefore get new ownership scopes after the upgrade; in-flight ones started
  under 7.3.x are not resumable by the same client. Authorization here keys on scopes only, so
  the write surface is unaffected.

## [7.3.4] - 2026-11-13

### Changed

- Release built with genefoundry-router v0.10.17 reusable workflows (recovery/attestation fixes).
- CI: re-pin the reusable container CI/release workflows to genefoundry-router v0.10.17 (`2cd86e3`), picking up the release recovery-path platform fix (v0.10.14), `validate-config` applying the evidence assembler's data predicate (v0.10.16), and recovery attestation verification, the GHCR tag race and partial-rerun evidence lookup fixes (v0.10.17).

## [7.3.3] - 2026-11-13

### Fixed

- Release metadata no longer claims a pinned dataset that does not exist. `container-release.json`
  declared `data.mode: restored-database` with release tag `observed-2026.07.13` and a sha256
  digest, but no data artifact was ever published or restored: the corpus is the live PubTator3
  API, and PostgreSQL holds only state written at runtime (review sessions and contexts, passages
  and the embeddings computed for them, full-text retrieval attempts, benchmark runs). The release now declares `data.mode: none` and
  `definitions.contract: data-independent`, so the release workflow proves the MCP definitions
  are identical across two fresh runtime contexts instead of sealing a digest of nothing
  (genefoundry-router#63). The bundled embedding model stays pinned by revision + sha256 at
  build time and is covered by the image digest.

## [7.3.2] - 2026-11-13

### Fixed

- Contract-Truth: every PMID input (20 parameters across 16 tools, e.g. `pmids`, `pmid`,
  `must_include_pmids`, `prioritize_pmids`, `selected_pmids`) advertised "any string" while the
  runtime only accepts numeric PMIDs. They now share one `Pmid` schema type whose `pattern` is
  the exact regex `normalize_pmid` enforces (`PMID_PATTERN`: ASCII digits, optional
  case-insensitive `PMID:` prefix, surrounding whitespace).
- `normalize_pmid` accepted non-ASCII digits (`str.isdigit()` admits Arabic-Indic, fullwidth and
  superscript digits) and passed them upstream; it now accepts ASCII `[0-9]` only, and the
  `field_errors` reason says so. `get_publication_citation_graph` and
  `find_related_evidence_candidates` now return that same reason for a bad `pmid` (was a
  generic "invalid value").

## [7.3.1] - 2026-11-12

### Fixed

- Every caller-fixable error now names the bad argument in `field_errors` (acceptance D4; the
  #248 mapping only covered `*Request` model errors and missing/unexpected arguments).
  Type, constraint and union failures from argument validation are named, and a
  service-layer `ValueError` that names a declared parameter (e.g. `search_literature`
  `year_min=2025, year_max=2020`) is returned as `Invalid MCP arguments.` with both fields,
  not a generic "could not complete" + diagnostics detour. Reasons that could echo a caller
  value (custom validator text) are fixed strings; argument errors no longer suggest a
  fallback call that replays the bad arguments.
- One PMID check for every tool: non-numeric PMIDs (`["abc123"]`) are rejected as
  `invalid_input` on `get_publication_passages` (was `success: true` / `not_retrievable`),
  `index_review_evidence`, `inspect_review_index`, `suggest_corpus.must_include_pmids` and
  `get_review_context_batch.prioritize_pmids`, exactly as `get_publication_metadata` does.
  `PMID:`-prefixed IDs are normalized everywhere.
- `coverage_by_pmid` reports `abstract_only` (not `unknown`) when
  `coverage_reason_by_pmid` is `full_text_not_available`, and the contradictory
  "returned abstract-only passages" warning is no longer added when none were returned.

### Added

- `make install-embeddings` installs the `embeddings` extra, so local runs can rerank.

## [7.3.0] - 2026-11-12

### Added

- Embedding rerank for review retrieval is reachable and on by default (#182). The image ships
  a CPU-only ONNX runtime (`onnxruntime` + `tokenizers` + `numpy`; no torch) and a baked,
  pinned int8 `BAAI/bge-small-en-v1.5` model (revision + sha256) under `/opt/models`; nothing
  is fetched at request time. Image size 228 MB -> 408 MB (torch CPU would add ~1.1 GB and
  breaks the 64 MiB per-file image gate); no new CVEs.
- `pubtator-link embeddings backfill --all | --review-id ID` (`make embeddings-backfill`):
  batched, progress-reporting, idempotent and resumable embedding of an existing corpus.
- Review-context responses (single and batch) carry `ranking` (`lexical` or
  `lexical_top_k_dense_rrf`) and `warnings` that say when an enabled rerank was skipped or
  partial and why; the fallback log is now WARNING.
- `benchmarks/rerank_eval/` + `make eval-rerank`: deterministic offline eval. Review retrieval
  (36 PubMedQA questions over local indexes): hit@1 0.61 -> 0.89, nDCG@10 0.624 -> 0.902.
  `search_literature` is unchanged: the gold paper is in PubTator3's top 50 for only 12% of
  69 labeled queries, so no reranker can help there (documented, not shipped).

### Changed

- Defaults: `REVIEW_EMBEDDING_RERANK_ENABLED=true`, `REVIEW_EMBEDDING_RRF_K=10` (was 60),
  `REVIEW_EMBEDDING_BATCH_SIZE=8` (was 32; 3x less peak memory and faster on CPU). The
  `embeddings` extra replaces sentence-transformers/torch; `REVIEW_EMBEDDING_DEVICE` is
  replaced by `REVIEW_EMBEDDING_MODEL_DIR`.

### Fixed

- The "provider unavailable" guard could never fire; the provider now loads eagerly, so a
  missing extra or model logs a WARNING and the response says rerank was skipped.
- `list_passages_missing_embeddings` filtered missing/stale rows after `LIMIT`, so a chunked
  backfill re-listed already-embedded rows and stopped early; the filter is now in SQL.

## [7.2.1] - 2026-11-12

### Security

- `search_literature` hit abstracts (populated since 7.2.0, #246) are fenced as Response-Envelope
  v1.1 `untrusted_text` objects (`kind`, `text`, `provenance`, `raw_sha256`) with the same
  `fence_untrusted_text` helper as passage text, so forbidden control/bidi/zero-width code points
  are stripped. MCP only; the REST surface is unchanged.

## [7.2.0] - 2026-11-12

### Added

- `get_publication_passages` returns `dropped_summary` (`{reason: {section: count}}`) and
  `truncated_sections`; individual `dropped` rows are listed only at `verbosity='full'`. With
  explicit `sections`, `max_passages_per_pmid` applies per PMID and section, so requested TABLE
  passages are no longer starved by RESULTS (#244).

### Fixed

- `mcp_tool_failed` (and every stdlib `extra=` log) now carries its fields (`tool_name`,
  `error_code`, `latency_ms`, `exception_type`) in the JSON log line; a non-request pydantic
  failure inside a tool is reported `internal`, not `invalid_input` (#248).
- `get_publication_passages` / `get_review_context` advertised integer bounds looser than the
  request model, so in-schema values failed as `invalid_input`; bounds aligned and guarded (#248).
- `get_publication_passages` falls back to the PubTator abstract export when biocjson 400s or
  drops a PMID (`coverage_reason=biocjson_unavailable_pubtator_fallback`); a PMID neither
  export returns is `not_retrievable` instead of a whole-call failure (#247).
- `search_literature` `metadata='with_abstract'`/`'full'` (and MCP standard/full response
  modes) return the abstract, with a warning naming PMIDs that have none upstream (#246).
- Request-model validation errors (e.g. a non-numeric PMID) return `field_errors` naming the
  field instead of a generic message and a `diagnostics` detour (#248).
- `search_literature` (gene-symbol queries, relevance page 1) promotes hits whose title holds
  the query terms (or its gene symbols) from the first 3 upstream pages, so discovery papers
  such as PMID 31732614 are no longer buried (#243).
- Full-text section requests on abstract-only (non open-access) PMIDs report
  `coverage_reason=full_text_not_available` with a recovery warning (#239).

## [7.1.20] - 2026-11-11

### Security

- Fleet dependency sweep: joserfc 1.8.0, fastmcp 3.4.11 (floor 3.4.10), opentelemetry-api 1.45.2,
  filelock 4.2.10, virtualenv 21.15.6, setuptools 84.2.1 and the rest of the lock refreshed
  (all open Dependabot alerts), GitHub Actions SHA bumps, router reusable workflows re-pinned to v0.10.10.

## [7.1.19] - 2026-10-28

### Security

- Authlib 1.9.1 (CVE-2026-96760 critical, CVE-2026-114615/114616 high) and dnspython 2.9.0
  (CVE-2026-114605 high); both transitive, lock-only bump.

### Fixed

- `search_literature` warns when a sparsely indexed publication type (Case Reports, Clinical Study,
  Comparative Study, Observational Study, Validation Study, Systematic Review) is filtered on: PubTator3
  tags only a few percent of PubMed records with these, so few or zero hits do not mean none exist (#230).
- MCP argument errors are actionable: `get_publication_annotations` rejects `full=true` with
  `format=pubtator` up front with a `field_errors` entry, argument errors no longer point to
  `diagnostics`, and unexpected arguments are named in `field_errors` instead of `"unknown"` (#231).

## [7.1.18] - 2026-10-20

### Security

- certifi 2026.10.19: drops emSign root CAs whose intermediate CA keys were compromised (critical).

### Changed

- Unify on Python 3.14 (`requires-python`, `.python-version`, ruff and mypy targets, CI single-version
  matrix, router reusable workflows v0.10.5); cancel superseded PR runs; Dependabot no longer proposes
  Python minor jumps.

## [7.1.17] - 2026-10-20

### Fixed

- Revert the `pgvector/pgvector` sidecar to the previously reviewed `0.8.6-pg18-trixie`
  (`sha256:1963bc48…`) in the Compose files and the `container-release.json` deployed-sidecar
  manifest. 7.1.15 moved it to 0.8.7, which the fleet deploy controller rejects without a
  separately reviewed sidecar exception, leaving 7.1.15/7.1.16 undeployable. pgvector 0.8.7 only
  fixes an IVFFlat index-build buffer overflow and an `avg` aggregate error; pubtator-link builds
  no IVFFlat index (embeddings use exact scans) and does not aggregate vectors, so nothing is lost.
- Guard test: the pgvector digest must be identical across every Compose file and the release
  manifest. Dependabot now ignores `pgvector/pgvector`, so the sidecar moves only by deliberate PR.

## [7.1.16] - 2026-10-20

### Security

- Upgrade `fsspec` 2026.4.0 -> 2026.6.0 (Dependabot alert #46; first patched version 2026.6.0).

## [7.1.15] - 2026-10-20

### Security

- Upgrade `mcp` to 1.30.0 (Dependabot alert on the locked `mcp` version; fixed version 1.30.0).

### Changed

- Dependency bumps: `mcp` 1.30.0, `pydantic` 2.14.1, `pydantic-core` 2.50.1, `pydantic-settings` 2.16.1, `ruff` 0.17.1, `mypy` 2.4.0, `transformers` 5.20.2, `torch` 2.14.1, `fastapi` 0.143.2, `huggingface-hub` 1.33.0, and other dev/runtime transitive packages (Dependabot group sweep).
- CI actions: `astral-sh/setup-uv` v10.3.0, `github/codeql-action` v4.38.3 (SHA-pinned).
- Router reusable workflows (`_container-ci.yml`, `_container-release.yml`) pinned to genefoundry-router v0.10.4.
- `pgvector/pgvector` Compose image 0.8.6-pg18-trixie -> 0.8.7-pg18-trixie (digest-pinned, deployed sidecar manifest updated).

## [7.1.14] - 2026-10-04

### Fixed

- Ensure parent review exists when recording audit events, preventing foreign key constraint violations on `review_id='demo'` (#208).
- Add migration `0007_review_demo_fallback.sql` and seed default fallback review in `review_schema.sql` (#208).

## [7.1.13] - 2026-10-03

- Update FastAPI, pytest-mock, and OpenTelemetry; remove unused importlib-metadata/zipp lock entries.

## [7.1.12] - 2026-10-03

### Security

- Refresh targeted dependency security updates, including PyJWT, and pin reusable container workflows to the verified router v0.9.3 source.

### Changed

- Refresh the digest-pinned Python 3.14 slim base image and update pinned GitHub Actions.
- Upgrade the optional embeddings extra to PyTorch 2.14.0 and verify CPU imports.

## [7.1.11] - 2026-09-18

### Security

- Resolve CVE-2026-9856 by upgrading `transformers` to `>=5.10.0` (and `sentence-transformers` to `>=6.0.1`).
- Apply security updates to Debian runtime packages with `apt-get upgrade -y`.

### Changed

- Bump dependencies: `pydantic>=2.13.5`, `orjson>=3.12.0`, `gunicorn>=26.2.0`, `mypy>=2.3.1`.
- Update GitHub Actions pins: `setup-uv` v10.1.0, `codeql-action` v4.38.0, and reusable container workflows to `genefoundry-router` v0.9.1.
- Add dependabot dependency grouping for `uv` and `github-actions`.

## [7.1.10] - 2026-09-02

### Changed

- Deploy: declare the image's numeric uid:gid in docker/docker-compose.npm.yml so the fleet
  controller can deploy the service; a guard test keeps `user` numeric and non-root wherever it
  appears in the deployed overlay and the release Compose files.

## [7.1.9] - 2026-08-31

### Security

- Pin reusable container CI and release workflows to the released v0.8.3 trusted-builder
  revision, replacing the older v0.8.2 control-plane reference.
- Preserve exact repository identity in the README gate when verification runs from an isolated
  Git worktree.
- Upgrade the final image's OpenSSL packages from the current Debian security index and align both
  production services with the restart policy required by the v0.8.3 container gate.

## [7.1.8] - 2026-08-31

### Changed

- Consolidate the dependency union: NumPy 2.5.2, Ruff 0.16.3, Typer 0.27.1,
  FastMCP 3.4.7, and Uvicorn 0.52.3.
- Refresh `setup-uv` to v10.0.1 and pin both reusable container workflows to
  the immutable genefoundry-router v0.8.2 commit.
- Refresh the digest-pinned Python runtime and apply its OpenSSL security
  update; bound text-annotation MCP retrieval so a transient upstream retry
  returns the standard error envelope before the client deadline.

## [7.1.7] - 2026-08-10

### Security

- Update `cryptography` to 50.0.0 and retain a production image with zero
  fixable High or Critical findings under the fleet container policy.

### Changed

- Update Uvicorn to 0.52.1, FastMCP to 3.4.6, sentence-transformers to 5.7.0,
  and pgvector to the verified 0.8.6 production digest.
- Refresh pinned CI actions and use the released genefoundry-router v0.7.6
  reusable container workflows.

## [7.1.6] - 2026-07-30

### Changed

- **CI tests the interpreter that actually ships.** The `quality` job now runs
  on a `["3.12", "3.14"]` matrix instead of 3.12 only. `docker/Dockerfile`
  ships `python:3.14-slim`, so until now the unit and integration suites were
  never exercised on the interpreter that reaches production — only the image
  itself was, via `container-ci`/`conformance`. A 3.14-only stdlib or typing
  regression would have shipped uncaught. 3.12 stays in the matrix because it
  is the declared `requires-python` floor; dropping it would make that floor a
  false claim. The coverage gate still runs once (on 3.14, push to `main`), so
  the change costs one extra fast test run per event, not two coverage runs.
  `requires-python`, ruff `target-version` and mypy `python_version` are
  deliberately unchanged at 3.12.
- **The matrix is forced with `UV_PYTHON`, not just `setup-python`.** `uv`
  resolves its interpreter from `.python-version` (pinned to 3.12 for local dev)
  *before* it consults `PATH`, so `actions/setup-python` alone does not move it:
  both legs would have built a 3.12 environment and the "3.14" leg would have
  tested the floor twice — green, and meaningless. The job now exports
  `UV_PYTHON: ${{ matrix.python-version }}`, which outranks `.python-version`
  and applies to every `uv run` inside `make ci-local`, not only the explicit
  `uv sync`. `test_ci_tests_both_the_requires_python_floor_and_the_shipped_interpreter`
  pins all of this so a future base-image bump cannot silently drift out of CI.

## [7.1.5] - 2026-07-30

### Security

- **setuptools 81.0.0 → 83.0.0.** Closes the repository's open Dependabot alert:
  setuptools < 83.0.0 allows a `MANIFEST.in` exclusion bypass when building an
  sdist, via a Unicode NFC/NFD normalization collision on normalization-folding
  filesystems (macOS APFS/HFS+), so an explicitly excluded file could still be
  packaged. Medium severity, lock-only (setuptools is transitive via `torch`).

### Changed

- **Dependency sweep.** `fastapi` 0.139.0 → 0.141.1, `prometheus-client`
  0.25.0 → 0.26.0, `typer` 0.26.8 → 0.27.0, `ruff` 0.15.21 → 0.16.0,
  `pre-commit` 4.6.0 → 4.6.1.
- **Ruff rule set pinned with `select`.** ruff 0.16 grew its implicit default
  rule set from 59 to 413 rules, so the previous `extend-select` would have
  silently enabled ~350 unopted rules. The rule list is unchanged and already
  supersets ruff's pre-0.16 default, so enforced lint policy is identical.
- **Pinned GitHub Actions refreshed.** `actions/checkout` 7.0.0 → 7.0.1,
  `actions/setup-python` 6.3.0 → 7.0.0, `astral-sh/setup-uv` 8.3.2 → 9.0.0.
  Every pin comment in `.github/workflows/` was verified against the upstream
  tag its SHA actually resolves to.

## [7.1.4] - 2026-07-16

### Fixed

- **Release publication.** Reissued the verified v7.1.3 cursor-continuation fix as a
  clean immutable release after the earlier GitHub release record could not be republished.
  There are no runtime changes beyond the reported package version.

## [7.1.3] - 2026-07-16

### Fixed

- **Research-session cursor continuation.** Decoded `updated_at` cursor values are now
  bound to PostgreSQL as Python datetimes, so valid second and subsequent pages no longer
  fail asyncpg's `timestamptz` parameter validation.

## [7.1.2] - 2026-07-16

### Fixed

- **Research-session paging.** Compact list pages now convert asyncpg record rows before
  Pydantic validation, so valid bounded requests return their persisted session summaries.
  Unexpected execution validation errors are no longer reported to callers as invalid
  `limit` parameters.

## [7.1.1] - 2026-07-15

### Fixed

- **Safe evidence contracts.** Variant evidence now keeps exact/equivalent source
  classifications separate from broad candidate variants; relation endpoints select the
  opposite endpoint; PMC annotations consistently classify missing IDs; and persisted
  research-session lists are compact, cursor-paginated summaries with deterministic
  scope-aware cursors.
- **Profile-reachable workflows.** `readonly` only advertises its direct retrieval chain
  ending in `get_publication_passages`; `lean` and `full` expose only tools available in
  their authenticated profiles. Capability payloads, prompts, persisted review context,
  and diagnostics no longer leak unreachable tool guidance.

### Changed

- Re-vendored the behaviour conformance gate from genefoundry-router `56db958`
  (`docs/conformance/behaviour.py` blob `c69801687`) so live MCP contract checks
  treat not-found example probes as inconclusive and keep empty auxiliary objects
  from hiding counted rows.

## [7.1.0] - 2026-07-15

Edge authentication. Adds an optional Keycloak-OAuth mode so a single `/mcp` can serve both
standalone OAuth users (claude.ai connectors, Claude Code, scripts) and the router — the latter
with its own static service token, never the caller's — both reaching the full writeable tool
surface. The default (`AUTH_MODE=none`) is unchanged and backwards-compatible, so the released
image is safe to publish before Keycloak exists.

### Added

- **`PUBTATOR_LINK_AUTH_MODE=oauth`** — one `/mcp` accepts a Keycloak JWT **or** the router's
  static service token via FastMCP `MultiAuth`. The JWT verifier is audience-bound to the
  resource URI, and Protected-Resource-Metadata is served so the claude.ai OAuth flow completes.
- **Write-scope authorization** — `PUBTATOR_LINK_REQUIRE_WRITE_SCOPE` (default `false` =
  write-for-all-authenticated) gates the authoritative `WRITE_TOOLS` on the `pubtator:write` scope.
- **Deployment** — a commented oauth+full go-live block and a `FASTMCP_HOME` client-store volume
  in the production overlay; `docs/SECURITY.md` documents the model and a Keycloak operator runbook.

### Security

- In `oauth` mode the mutating REST review routes (`/api/reviews/*`) are **not registered**,
  closing an unauthenticated write path to the review database that lives outside the MCP mount.
- Audience binding rejects tokens minted for other backends; `PUBLIC_BASE_URL` is validated as a
  bare origin and `JWT_AUDIENCE` must equal `PUBLIC_BASE_URL + /mcp`, preventing a doubled
  `/mcp/mcp` protected-resource advertisement.

### Changed

- **Conformance gate re-vendored** (`tests/conformance/behaviour.py`, byte-identical to
  genefoundry-router). A `not_found` on a tool's own documented example is now treated as
  inconclusive rather than a failure: `get_research_session_status` is keyed on a runtime-issued
  session handle whose example can never resolve against a fresh deployment, so its honest
  `not_found` (correct, and made cleaner by the 7.0.0 error-egress fix) no longer red-flags the
  server. A malformed example (`invalid_input`) still fails the gate. Test-only; the released image
  is unaffected.
- **The public `/mcp` endpoint is now open for read-only access.** The production
  overlay no longer sets `PUBTATOR_LINK_MCP_SERVICE_TOKEN`, so
  `MCPServiceAuthMiddleware` is not installed and a direct unauthenticated `/mcp`
  request returns `200` instead of `401 {"error":"unauthorized"}`. The endpoint
  serves only read-only public PubTator3 literature data
  (`PUBTATOR_LINK_MCP_PROFILE=readonly`, unauthenticated writes disabled), so a
  service-token gate on the public transport is not warranted. To re-enable bearer
  auth, restore the (now commented) `PUBTATOR_LINK_MCP_SERVICE_TOKEN` line in
  `docker-compose.prod.yml` and supply the token from the secret store. Compose-only
  change; the released image is unaffected.

## [7.0.0] - 2026-07-15

MCP contract hardening (genefoundry-router#126). Adopts the Tool-Surface Budget Standard v1 and
the Tool-Schema Documentation Standard v1, closes the `error_code` enum, and fixes the `isError`
protocol flag. Major because several tool parameters that were advertised as optional but always
required at runtime are now declared required (a call form that previously failed at runtime now
fails at schema validation instead).

### Changed

- **Tool surface cut from ~73,300 tokens to ~13,600 tokens (–81%).** `output_schema=None` on every
  tool suppresses the published response schemas (87% of the old surface; the model never reads
  them and `structuredContent` is unaffected for the dict envelopes every tool returns), and
  `FastMCP(dereference_schemas=False)` stops inlining `$defs`. A new advertised-schema compaction
  pass (`schema_compaction.py`) collapses redundant `anyOf[X, null]` nullable wrappers and strips
  auto-generated `title` noise without touching descriptions, enums, or runtime validation. No
  tool definition exceeds the 1,200-token per-tool ceiling. The whole-server surface remains above
  the 10,000-token target because a fully documented 35-tool surface cannot fit under it without
  splitting tools (out of scope here — it would force a router drift recapture); the Documentation
  Standard takes precedence over the budget in that conflict.
- **Every input property across all 35 tools now carries a `description`** (was 1%); every required
  and array-typed property carries `examples`; every closed vocabulary (search sections, BioC
  passage sections, PubMed publication types, response modes, …) is declared as a `Literal` enum so
  an out-of-vocabulary value is rejected with `invalid_input` instead of silently returning zero
  results.
- **`error_code` is closed to the six-value fleet enum** (`invalid_input`, `not_found`,
  `ambiguous_query`, `upstream_unavailable`, `rate_limited`, `internal`). Internal reasons
  (`validation_failed`, `internal_error`, `review_index_unavailable`, `review_schema_not_current`,
  `curated_url_rejected`, `output_validation_failed`) are projected onto the canon while still
  driving recovery text. A bad argument now answers `invalid_input` (never `not_found`) and names
  the accepted parameters.

### Fixed

- **Error envelopes now set the MCP `isError: true` flag.** Every `success: false` envelope is
  returned as `ToolResult(is_error=True, …)` so a client branching on `isError` sees the failure
  and surfaces it to the model, while keeping the structured envelope. A returned dict alone left
  `isError` false, so failures read as successful calls.
- **Silently-empty filters closed.** `search_literature` / `search_guidelines` `sections` and
  `publication_types`, and `get_publication_passages` / `estimate_publication_context` `sections`,
  matched nothing (with `success: true`) for a mis-cased or unknown value; the declared enums now
  reject it.

### Fixed (re-review round)

- **No advertised call form is uncallable.** The now-redundant alias parameters (`query`/`text`
  synonyms, singular `pmid`, citation-graph `doi`/`query`, topic-map `topic`/`question`/`seed_pmids`)
  are **removed** rather than left in the schema as documented-but-uncallable alternatives. Pass the
  canonical primary parameter; a single PMID goes in the `pmids` list.
- **Silently-empty filter, closed at the class level.** The advanced `filters` JSON `type` is now
  validated against the same publication-type vocabulary as the flat `publication_types` enum, so
  `{"type":["review"]}` is rejected as `invalid_input` instead of bypassing the enum and returning
  an empty success. `find_entity_relations.relation_type`/`target_entity_type` and
  `get_server_capabilities.details` are now declared enums (subset of the runtime vocabulary).
- **Error canonicalization at the egress.** A tool error raised *outside* `run_mcp_tool` (and the
  tool-storage layout a fresh server uses) previously reached the wire as `isError:true` with
  `structuredContent:null`; the handler now wraps tools from both FastMCP registries and re-shapes
  any raised error into a flat envelope with a six-value `error_code` (original under
  `error_subtype`). `text_annotation_degraded` and the audit-export path now carry a canonical
  top-level `error_code`.
- **Honest filtered pagination.** A PMID-filtered `inspect_review_index` computed remaining counts
  and the next cursor from GLOBAL totals — over-reporting remaining and repeating cursors after an
  empty filtered page (a loop). It is now bounded by page fullness under a filter, with remaining
  reported as unknown rather than a global number.
- **Honest fallback totals.** The local single-page search fallback no longer overwrites `total`
  with one page's match count and `total_pages` with 1; it reports a lower bound plus `has_more` so
  the client is never falsely told retrieval is complete.

### Migration

- `search_literature.text`, `search_guidelines.text`, `search_biomedical_entities.query`,
  `get_mesh.query`, `suggest_corpus.question`, `build_topic_literature_map.query`,
  `get_publication_passages.pmids`, `get_publication_metadata.pmids`,
  `get_publication_annotations.pmids`, `estimate_publication_context.pmids`,
  `find_related_articles.pmids`, `preflight_review_sources.pmids`,
  `get_publication_citation_graph.pmid`, `get_variant_evidence.variant`, and
  `get_review_context.question`/`get_review_context_batch.queries` are now **required** (they were
  always required at runtime), and the redundant singular/synonym alias parameters have been
  **removed**. Resolve a DOI or free-text to a PMID first (`convert_article_ids` / `search_literature`)
  for `get_publication_citation_graph`.
- Section filters on `get_publication_passages` / `estimate_publication_context` now accept the
  canonical uppercase BioC labels; publication-type and search-section filters accept the declared
  case-sensitive vocabularies.

### Conformance

- Behaviour Conformance v1 gate vendored (`tests/conformance/behaviour.py`,
  `test_behaviour_v1.py`) and wired into `conformance.yml`. Against a locally-running server:
  **CONFORMANT — 257 pass, 0 fail, 0 UNGATED** (29 inconclusive: review re-RAG tools skipped with
  no database). A regression test pins the tool surface under budget.

## [6.1.6] - 2026-07-14

### Fixed

- **The NPM deployment would have lost its public hostname on the next deploy.**
  `docker-compose.prod.yml` sets `container_name: !reset null` on both
  `pubtator-link` and `pubtator-postgres`. That is correct for the standalone
  production stack it targets, but the deployed chain is
  `docker-compose.yml -f docker-compose.prod.yml -f docker-compose.npm.yml`, and
  Nginx Proxy Manager forwards to a **container name** on the shared network — the
  live proxy host emits `proxy_pass http://pubtator_link_server:8000;`. With the name
  reset, Compose would have named the container `pubtator-link-pubtator-link-1`, NPM
  could not have resolved it, and `pubtator-link.genefoundry.org` would have started
  returning 502 the moment the server pulled this compose. The NPM overlay now
  restores `container_name` (`pubtator_link_server`, `pubtator_link_postgres`) for the
  topology that depends on it. `docker-compose.prod.yml` is untouched.

## [6.1.5] - 2026-07-13

### Fixed

- Release evidence now states the data contract this repository actually
  declares. The reusable release workflow hardcoded `--contract
  data-independent` and `data_requirements: {"mode":"none"}`, so the signed
  release manifest claimed the image binds to no data while
  `container-release.json` declares `data-bound` with a pinned
  `restored-database` corpus. Re-pinned the container CI and release callers to
  the corrected standard revision
  (`86b11f7ed062ed84dfddcbd309e34da88f3dae5b`), which reads the contract and the
  data identity from `container-release.json`.
- This also activates `_require_data_binding`, which previously returned early
  for a `data-independent` contract. The release now asserts that the captured
  data identity equals the pinned `data.release_tag` and `data.digest` instead
  of silently skipping the strongest assertion in the evidence chain.

## [6.1.4] - 2026-07-13

### Changed

- Adopt the GeneFoundry router container-release standard: SHA-pinned reusable
  container CI/release callers, digest-only production image configuration,
  code-only Docker context controls, and complete OCI image labels.
- Declare the `pubtator-postgres` pgvector sidecar as a `database`-role auxiliary
  service in `container-release.json` and harden it to the central Compose policy
  (digest-pinned untagged image, `read_only`, `cap_drop: ALL`,
  `no-new-privileges`, bounded `deploy` limits and logging, named-volume writable
  storage, no published ports).
- Production now runs the image's own Gunicorn default command instead of a
  Compose `command:` override.

## 6.1.3

### Changed

- Consolidated dependency maintenance (supersedes Dependabot #112-#118):
  - `fastapi` 0.136.1 -> 0.139.0 (floor raised to `>=0.139.0`).
  - `uvicorn[standard]` 0.48.0 -> 0.51.0 (floor raised to `>=0.51.0`).
  - `sentence-transformers` 5.5.1 -> 5.6.0 (optional `embeddings` extra).
  - `mypy` 2.1.0 -> 2.3.0 (floor raised to `>=2.2.0`; latest compatible locked).
  - `ruff` 0.15.18 -> 0.15.21.
  - `astral-sh/setup-uv` 8.3.0 -> 8.3.2 (SHA-pinned) across the CI, Docker,
    release, and conformance workflows.
  - `pgvector/pgvector` Compose image 0.8.4-pg18-trixie -> 0.8.5-pg18-trixie,
    re-pinned to the new multi-arch index digest.


## 6.1.2

### Security

- Defense in depth: guard the FastMCP-core not-found reflection surface. Core
  echoed the caller's own requested tool name / resource URI / prompt name (with
  any control/zero-width/bidi/NUL code points) back to the caller and into logs
  before backend middleware ran. A layered guard (registry preflight, resource
  boundary, protocol-handler backstop, and a validation-log scrub filter) now
  answers unknown tools/resources/prompts with fixed, input-free messages and
  neutralizes the framework log records at their source loggers and FastMCP's own
  handlers. Caller self-reflection surface; research use only.

## 6.1.1

### Security

- Defense in depth: the MCP error path no longer echoes upstream API error-body
  text or exception detail into caller-visible messages/partial-success
  rows/validation frames/resources (fixed typed classifications), caller-visible
  strings are sanitized of control/zero-width/bidi/NUL code points, hostile
  review identifiers are rejected without echo, and raw exception text is kept
  out of logs. Research use only.

## 6.1.0

### Security

- Re-enabled FastMCP 3.4.4 strict Host/Origin protection (additive;
  service-token write-boundary + public /health preserved).

## 6.0.0

### BREAKING

- Passage-bearing MCP tool fields now return structured `untrusted_text_v1`
  envelopes instead of raw strings. The envelopes preserve the original
  Unicode passage body while structurally fencing it from model instructions,
  escaping delimiter-like code points, and attaching source provenance. REST
  and service-layer passage contracts remain unchanged.

## 5.0.0

### BREAKING

- The default and hosted MCP profile is now `readonly`. The canonical eight state-changing
  review, annotation, indexing, and export tools are excluded from the public catalog.
- `export_review_audit_bundle` no longer accepts a caller-selected filesystem path. Callers use
  `save_to_file`; deployments must configure an export base directory, and the server creates a
  private generated JSON file beneath it.

### Security

- Require a router-owned Bearer credential on the effective MCP path while leaving `/health`
  available to infrastructure probes. Non-loopback write-profile binds fail startup without a
  service token; CLI and Gunicorn use the same validated bind settings.
- Create audit exports with exclusive no-follow semantics and mode `0600`, preventing symlink,
  overwrite, and caller-path races.
- Production and NPM Compose require the service token, explicitly select the read-only profile,
  and expose the application only behind the proxy.
- Upgrade Soup Sieve from 2.8.3 to 2.8.4, fixing HIGH-severity denial-of-service vulnerabilities
  CVE-2026-49476 and CVE-2026-49477.

## 4.0.4

### Changed

- **Release reconciliation.** Merges the consolidated Dependabot dependency
  sweep (previously tagged `4.0.2` on `origin/main`) into the security
  log-hardening release line (`4.0.2`–`4.0.3`). Both lineages had independently
  published a `4.0.2`; the version is bumped to `4.0.4` to strictly supersede
  both. The Dependabot dependency bumps (`structlog`, `numpy`, `fastmcp`,
  `orjson`, `typer`) and the `errors.py` fastmcp-3.4.3 `ValidationError` handling
  they carried are retained alongside all `4.0.2`/`4.0.3` security fixes. No new
  functional source changes beyond the merge.

## 4.0.3

### Security

- **No free-text query or raw exceptions in REST/service logs.** Several
  REST-route and service log sites rendered the free-text search query (GDPR
  Art. 9 — it can carry variant coordinates, phenotype text, or patient
  identifiers) and raw exception strings (which can carry a Postgres DSN,
  host/IP, or the query echoed back by an upstream error) into logs, despite
  the sanitized response returned to the caller. This completes the 4.0.2
  `mcp_tool_error` fix, which had scoped these pre-existing sites out.
  - `publication_service.search_publications` no longer logs `query=text` or
    `error=str(e)` (it logs `query_length` + `error_type` instead) and no longer
    embeds the raw query in the cache-miss log `cache_key`.
  - The PMC-export failure log now emits `error_type` rather than `error=str(e)`.
  - `handle_api_errors` (`dependencies/validation.py`), `annotations.py`,
    `cache.py`, and `dependencies/review.py` now log `error_type=type(e).__name__`
    instead of interpolating the raw exception string.
  - A sentinel regression guard asserts the query term and its echoed exception
    string are absent from all emitted log values.

## 4.0.2

### Security

- **No raw exceptions in MCP failure logs.** `mcp_tool_error`
  (`pubtator_link/mcp/errors.py`) no longer passes `exc_info` when logging a
  tool failure. The exception message and traceback could carry a Postgres
  DSN, credentials, host/IP, or free-text PII into logs despite the sanitized
  in-band envelope. The failure log now emits only the sanitized `error_code`
  and `exception_type` fields, matching `run_mcp_tool`.
- **CORS credentials disabled on the unauthenticated edge.** The CORS
  middleware now sets `allow_credentials=False` (this backend uses application
  session IDs, not CORS browser credentials) with a fail-closed startup guard
  rejecting the `allow_credentials=True` + wildcard-origin pair.

### Changed

- **Consolidated Dependabot dependency sweep.** Bumped `structlog`
  (`>=24.4.0,<26.0.0` → `>=26.1.0,<27.0.0`, major), `numpy`
  (`>=2.4.6,<3.0.0` → `>=2.5.1,<3.0.0`, major), `fastmcp` (3.4.2 → 3.4.3),
  `orjson` (3.11.8 → 3.11.9), and `typer` (0.26.7 → 0.26.8). CI `astral-sh/setup-uv`
  pinned 8.2.0 → 8.3.0 and the `pgvector/pgvector` Compose image bumped
  `0.8.3-pg18-trixie` → `0.8.4-pg18-trixie`. No source changes were required for the
  major bumps (structlog CalVer, numpy `asarray` usage unaffected).

## 4.0.1

### Fixed

- **MCP `serverInfo.version` now advertises the package version** instead of the
  FastMCP framework version. `create_pubtator_mcp()` passes `version=__version__`
  to `FastMCP(...)`, so the `initialize` handshake reports `pubtator-link`'s own
  version (matching `/health`) rather than the bundled `fastmcp` release.

### Changed

- **Single-source versioning.** `pubtator_link.__version__` now derives from the
  installed package metadata (`importlib.metadata.version("pubtator-link")`)
  rather than a hardcoded literal. `pyproject.toml [project].version` is the sole
  source of truth.

## 4.0.0

### BREAKING: GeneFoundry Response-Envelope Standard v1 (flat banner)

`run_mcp_tool` (`pubtator_link/mcp/errors.py`) no longer raises
`fastmcp.exceptions.ToolError` on execution or argument-validation failure.
Every MCP tool now returns a flat `success: false` envelope **in-band**
instead — `{success, error_code, message, retryable, fallback_tool,
fallback_args, recovery_action, _meta{tool, next_commands,
unsafe_for_clinical_use}}` — and the wire-level MCP `isError` flag is still
set to `true` (via `ToolResult(is_error=True, structured_content=...)`,
verified against the installed `fastmcp==3.4.2`), so clients keep seeing a
protocol-level error while also getting a structured, parseable payload
instead of a JSON string buried in the error text.

- **`recovery` renamed to `recovery_action`** on every error envelope.
- **`_meta.tool` added** to both success and error envelopes (previously
  error envelopes only carried `_meta.next_commands` /
  `_meta.unsafe_for_clinical_use`; success envelopes carried no `_meta` at
  all unless the tool body set its own).
- **Success envelopes now always carry `_meta.unsafe_for_clinical_use` and
  `_meta.tool`**, backfilled by `run_mcp_tool` if the tool body did not
  already set them; existing payload keys (e.g. `results`/`result`,
  `next_commands`) are preserved, never dropped or replaced.
- Any tool caller that used `pytest.raises(ToolError)` /
  `json.loads(str(exc))` against this server's tools must instead inspect
  the returned `ToolResult.is_error` / `structured_content`, or (over MCP)
  the response's `isError` flag and `structuredContent` body.

No deprecation shims — pre-alpha, MAJOR bump.

## 3.0.1

- **Container & Deployment Hardening Standard v1**: pin the base image by digest
  (`python:3.14-slim@sha256:b877e50…`) for byte-reproducible builds (closes #86).

## 3.0.0

### BREAKING: GeneFoundry Logging & CLI Standard v1 (closes #58)

The command-line interface migrated from `argparse` to a single **typer** app
with **rich** output, and the server is now **Streamable HTTP only**.

- **CLI is now `typer`.** `pubtator_link/cli.py` exposes one
  `Typer(name="pubtator-link", no_args_is_help=True)` app with the standard
  commands: `serve`, `config [--validate]`, `health [--url]`, and `version`.
  `serve` accepts `--transport {unified,http}` (default `unified`),
  `--host`, `--port`, `--mcp-path`, `--log-level`, `--disable-docs`, and
  `--dev`. There is no bare-serve.
- **Single console script.** `[project.scripts]` is now
  `pubtator-link = "pubtator_link.cli:app"`. The `pubtator-link-mcp` console
  script and the root `server.py` / `mcp_server.py` entrypoints have been
  **removed**.
- **stdio removed.** The `stdio` transport, the `pubtator-link-mcp` entrypoint,
  `UnifiedServerManager.start_stdio_server`, and the stdio branches in
  `logging_config.py` / `config.py` are gone. The server speaks Streamable HTTP
  only — MCP at `/mcp`, health at `/health` (both unchanged). The removed CLI
  subcommands `test` / `entities` / `search` / `export` are not part of the
  standard surface; the `python -m pubtator_link.benchmarks` path is unaffected.
- **structlog logging confirmed on the canon.** `logging_config.py` now uses the
  canonical processor chain
  (`merge_contextvars → add_log_level → TimeStamper(iso) → StackInfoRenderer →
  set_exc_info → static fields`) with JSON (prod) / Console (dev) renderers and
  static `service`/`version` fields; the `asgi-correlation-id` request id is
  surfaced via `merge_contextvars`.
- **Docker / compose / Makefile / README** boot via `pubtator-link serve …`. The
  default image command and the base Compose stack use the typer CLI; the
  hardened production / NPM overlays keep their multi-worker Gunicorn entrypoint
  (`pubtator_link.server_manager:create_app()`), which is unaffected.

The MCP tool surface, services, and the `/health` / `/mcp` endpoints are
unchanged, so the `genefoundry-router` gateway is unaffected. No deprecation
shims — pre-alpha, MAJOR bump.

## 2.0.0

### BREAKING: GeneFoundry Tool-Naming Standard v1 (closes #57)

Every MCP tool name has dropped its redundant `pubtator_` self-prefix. Namespacing
is the gateway's job: the `genefoundry-router` mounts this server with
`mount(namespace="pubtator")`, so tools surface at the gateway as `pubtator_<tool>`,
and standalone MCP clients already namespace them as `mcp__pubtator-link__<tool>`.
The leaf-level prefix was redundant and caused double-prefixing
(`pubtator_pubtator_search_literature`) at the gateway.

There are **no deprecation aliases** — the old prefixed names are removed
immediately. Update every call site, allowlist, and prompt to the new names. The
canonical gateway **namespace token** for this server is `pubtator`.

In addition to the prefix drop, the direct verb synonyms `lookup`/`fetch`/`retrieve`
were normalized to the canonical verb `get`. Genuinely non-CRUD action /
orchestration / meta tools (`build`/`convert`/`estimate`/`export`/`index`/`inspect`/
`submit`/`add`/`record`/`preflight`/`stage`/`suggest`/`ground` plus
`review_quickstart`/`workflow_help`/`diagnostics`) keep their verbs; harmonizing
those is deferred to a fleet-level decision.

#### Tool rename map (old → new)

| Old name | New name |
| --- | --- |
| `pubtator_search_literature` | `search_literature` |
| `pubtator_search_guidelines` | `search_guidelines` |
| `pubtator_search_biomedical_entities` | `search_biomedical_entities` |
| `pubtator_find_entity_relations` | `find_entity_relations` |
| `pubtator_find_related_articles` | `find_related_articles` |
| `pubtator_find_related_evidence_candidates` | `find_related_evidence_candidates` |
| `pubtator_lookup_variant_evidence` | `get_variant_evidence` |
| `pubtator_lookup_citation` | `get_citation` |
| `pubtator_lookup_mesh` | `get_mesh` |
| `pubtator_fetch_publication_annotations` | `get_publication_annotations` |
| `pubtator_fetch_pmc_annotations` | `get_pmc_annotations` |
| `pubtator_get_publication_passages` | `get_publication_passages` |
| `pubtator_get_publication_metadata` | `get_publication_metadata` |
| `pubtator_get_publication_citation_graph` | `get_publication_citation_graph` |
| `pubtator_get_text_annotation_results` | `get_text_annotation_results` |
| `pubtator_get_server_capabilities` | `get_server_capabilities` |
| `pubtator_get_review_passages_by_id` | `get_review_passages_by_id` |
| `pubtator_get_review_audit_trail` | `get_review_audit_trail` |
| `pubtator_get_review_index_summary` | `get_review_index_summary` |
| `pubtator_get_neighboring_review_passages` | `get_neighboring_review_passages` |
| `pubtator_get_evidence_certainty` | `get_evidence_certainty` |
| `pubtator_get_research_session_status` | `get_research_session_status` |
| `pubtator_list_review_indexes` | `list_review_indexes` |
| `pubtator_list_evidence_certainty` | `list_evidence_certainty` |
| `pubtator_list_research_sessions` | `list_research_sessions` |
| `pubtator_build_topic_literature_map` | `build_topic_literature_map` |
| `pubtator_convert_article_ids` | `convert_article_ids` |
| `pubtator_estimate_publication_context` | `estimate_publication_context` |
| `pubtator_export_review_audit_bundle` | `export_review_audit_bundle` |
| `pubtator_index_review_evidence` | `index_review_evidence` |
| `pubtator_inspect_review_index` | `inspect_review_index` |
| `pubtator_submit_text_annotation` | `submit_text_annotation` |
| `pubtator_add_evidence_certainty` | `add_evidence_certainty` |
| `pubtator_record_review_context` | `record_review_context` |
| `pubtator_retrieve_review_context` | `get_review_context` |
| `pubtator_retrieve_review_context_batch` | `get_review_context_batch` |
| `pubtator_preflight_review_sources` | `preflight_review_sources` |
| `pubtator_stage_research_session` | `stage_research_session` |
| `pubtator_suggest_corpus` | `suggest_corpus` |
| `pubtator_ground_question` | `ground_question` |
| `pubtator_review_quickstart` | `review_quickstart` |
| `pubtator_workflow_help` | `workflow_help` |
| `pubtator_diagnostics` | `diagnostics` |

### Other changes

- Documented the canonical gateway namespace token (`pubtator`) and the Tool-Naming
  Standard v1 in the README.
- Added a CI guard (`tests/unit/test_tool_names.py`) asserting every registered tool
  name matches `^[a-z0-9_]{1,50}$`, never self-prefixes the `pubtator` namespace, and
  (outside the documented action/meta exemptions) starts with a canonical verb.
- Fixed profile-scoped capability filtering to recognize unprefixed tool names so
  full-only tools are no longer advertised under the `lean`/`readonly` profiles.

## Unreleased

- Disabled cache management endpoints by default and made cache clear semantics
  honest: full clears report actual entries cleared, while scoped pattern clears
  now return HTTP 400.
- Removed the unused broken `PublicationService.batch_export_publications()`
  helper.
- Added PubTator export retry metadata sidecars for review preparation audit
  rows without shared mutable client state.
- Corrected MCP review write annotations so append/create tools are marked
  non-idempotent and deduplicated indexing tools remain idempotent.
- Changed review preparation workers to atomically claim queued jobs in a short
  database transaction before running upstream fetch, parser, and embedding work.
- Documented MCP search metadata mapping for flat `publication_types`, `year_min`, and
  `year_max` arguments.
- Clarified that `source_fair` and `scarcity_first` are opt-in review retrieval budget
  strategies while `query_fair` remains the default.
- Documented stable citation keys and maps for durable downstream references.
- Added lifecycle guidance for repeated `index_review_evidence` calls and prompt-injection
  handling for retrieved article text.
