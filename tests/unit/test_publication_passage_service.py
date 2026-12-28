import pytest
from pydantic import ValidationError

from pubtator_link.models.publication_passages import (
    PublicationContextEstimateRequest,
    PublicationPassageRequest,
)
from pubtator_link.models.responses import PublicationExportResponse
from pubtator_link.services.degradation import degraded_mode_from_coverage
from pubtator_link.services.publication_passage_service import PublicationPassageService


class FakePublicationService:
    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        return {
            "export_data": {
                "documents": [
                    {
                        "id": "111",
                        "infons": {"pmcid": "PMC111"},
                        "passages": [
                            {"infons": {"section_type": "TITLE"}, "text": "Trial title"},
                            {"infons": {"section_type": "ABSTRACT"}, "text": "Abstract text"},
                            {"infons": {"section_type": "METHODS"}, "text": "Methods text"},
                            {"infons": {"section_type": "TABLE"}, "text": "Table text"},
                            {"infons": {"section_type": "REF"}, "text": "Reference text"},
                        ],
                    }
                ]
            }
        }


class AliasPublicationService:
    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        return {
            "export_data": {
                "documents": [
                    {
                        "id": "222",
                        "passages": [
                            {"infons": {"section_type": "ABSTR"}, "text": "Alias abstract"},
                            {"infons": {"section_type": "DISCUSS"}, "text": "Discussion"},
                            {"infons": {"section_type": "CONCL"}, "text": "Conclusion"},
                            {"infons": {"section_type": "references"}, "text": "Reference"},
                        ],
                    }
                ]
            }
        }


class LongPublicationService:
    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        return {
            "export_data": {
                "documents": [
                    {
                        "id": "333",
                        "passages": [
                            {"infons": {"section_type": "TITLE"}, "text": "A" * 400},
                            {"infons": {"section_type": "ABSTRACT"}, "text": "B" * 500},
                            {"infons": {"section_type": "METHODS"}, "text": "C" * 300},
                        ],
                    }
                ]
            }
        }


class LongStructuredAbstractService:
    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        return {
            "documents": [
                {
                    "id": "15053041",
                    "passages": [
                        {"infons": {"section_type": "TITLE"}, "text": "Aortic stiffness title"},
                        {"infons": {"section_type": "ABSTRACT"}, "text": "Background"},
                        {"infons": {"section_type": "ABSTRACT"}, "text": "Methods"},
                        {"infons": {"section_type": "ABSTRACT"}, "text": "Results"},
                        {"infons": {"section_type": "ABSTRACT"}, "text": "Conclusion"},
                        {"infons": {"section_type": "METHODS"}, "text": "Full text methods"},
                    ],
                }
            ]
        }


class RaisingPublicationService:
    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        raise RuntimeError("upstream unavailable")


class ModelDumpPublicationService:
    async def export_publications_list(
        self, pmids: list[str], format: str, full: bool
    ) -> PublicationExportResponse:
        return PublicationExportResponse(
            format=format,
            pmids=pmids,
            full_text=full,
            export_data={
                "documents": [
                    {
                        "id": "444",
                        "passages": [
                            {
                                "infons": {"section_type": "ABSTRACT"},
                                "text": "Model response abstract",
                            }
                        ],
                    }
                ]
            },
            count=1,
        )


def test_degraded_mode_from_coverage_prefers_most_severe_mode() -> None:
    assert degraded_mode_from_coverage({"1": "full_text", "2": "abstract_only"}) == "abstract_only"
    assert degraded_mode_from_coverage({"1": "title_only", "2": "abstract_only"}) == "metadata_only"
    assert degraded_mode_from_coverage({"1": "full_text"}) is None
    assert degraded_mode_from_coverage({}) is None


@pytest.mark.asyncio
async def test_get_publication_passages_filters_sections_and_references() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["111"], sections=["abstract", "table"])
    )

    assert response.success is True
    assert [passage.section for passage in response.passages] == ["abstract", "table"]
    assert [passage.text for passage in response.passages] == ["Abstract text", "Table text"]
    assert response.passages[0].passage_id == "PMID:111:abstract:0"
    # a TABLE request implies full text (#263)
    assert response.passages[0].source == "pubtator_full_bioc"
    assert "documents" not in response.model_dump()
    assert {drop.reason for drop in response.dropped} >= {"section_filtered", "reference_excluded"}


@pytest.mark.asyncio
async def test_get_publication_passages_enforces_char_budget_without_truncation() -> None:
    service = PublicationPassageService(LongPublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["333"], max_chars=1000, max_passages_per_pmid=10)
    )

    assert [passage.char_count for passage in response.passages] == [400, 500]
    assert [len(passage.text) for passage in response.passages] == [400, 500]
    assert any(drop.reason == "char_budget_exceeded" for drop in response.dropped)


@pytest.mark.asyncio
async def test_get_publication_passages_excludes_tables_when_requested() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["111"], include_tables=False, max_passages_per_pmid=10)
    )

    assert "table" not in [passage.section for passage in response.passages]
    assert any(drop.reason == "table_excluded" for drop in response.dropped)


@pytest.mark.asyncio
async def test_get_publication_passages_normalizes_aliases_and_section_filters() -> None:
    service = PublicationPassageService(AliasPublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(
            pmids=["222"],
            sections=["ABSTRACT", "discussion", "Conclusion", "REFERENCES"],
            include_references=True,
            max_passages_per_pmid=10,
        )
    )

    assert [passage.section for passage in response.passages] == [
        "abstract",
        "discussion",
        "conclusion",
        "references",
    ]
    assert response.passages[0].passage_id == "PMID:222:abstract:0"


@pytest.mark.asyncio
async def test_get_publication_passages_enforces_per_pmid_limit() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["111"], max_passages_per_pmid=2)
    )

    assert [passage.text for passage in response.passages] == ["Trial title", "Abstract text"]
    assert any(drop.reason == "max_passages_per_pmid_exceeded" for drop in response.dropped)


@pytest.mark.asyncio
async def test_get_publication_passages_reports_upstream_errors() -> None:
    service = PublicationPassageService(RaisingPublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["111"], mode="abstracts")
    )

    assert response.success is False
    assert response.passages == []
    assert [drop.reason for drop in response.dropped] == ["upstream_error"]


@pytest.mark.asyncio
async def test_get_publication_passages_accepts_export_response_models() -> None:
    service = PublicationPassageService(ModelDumpPublicationService())

    response = await service.get_passages(PublicationPassageRequest(pmids=["444"]))

    assert response.success is True
    assert [passage.text for passage in response.passages] == ["Model response abstract"]
    assert response.passages[0].passage_id == "PMID:444:abstract:0"


@pytest.mark.asyncio
async def test_publication_passages_unescapes_html_entities() -> None:
    class HtmlEntityPublicationService:
        async def export_publications_list(self, pmids: list[str], format: str, full: bool):
            return {
                "documents": [
                    {
                        "id": "11978239",
                        "passages": [
                            {
                                "infons": {"section_type": "ABSTRACT"},
                                "text": "p &lt; 0.05 and CRP &amp; fibrinogen improved.",
                            }
                        ],
                    }
                ]
            }

    service = PublicationPassageService(HtmlEntityPublicationService())
    response = await service.get_passages(PublicationPassageRequest(pmids=["11978239"]))

    assert response.passages[0].text == "p < 0.05 and CRP & fibrinogen improved."


@pytest.mark.asyncio
async def test_section_text_warns_when_only_abstract_passages_returned() -> None:
    class AbstractOnlyPublicationService:
        async def export_publications_list(self, pmids, format, full):
            return {
                "documents": [
                    {
                        "id": "39540697",
                        "passages": [
                            {"infons": {"section_type": "title"}, "text": "FMF in Childhood"},
                            {"infons": {"section_type": "abstract"}, "text": "FMF is common."},
                        ],
                    }
                ]
            }

    service = PublicationPassageService(AbstractOnlyPublicationService())
    response = await service.get_passages(
        PublicationPassageRequest(
            pmids=["39540697"],
            mode="section_text",
            full=True,
            max_passages_per_pmid=5,
        )
    )

    assert response.coverage_by_pmid["39540697"] == "abstract_only"
    assert response.failed_pmids == []
    assert any("No full-text section passages" in warning for warning in response.warnings)


@pytest.mark.asyncio
async def test_get_passages_sets_degraded_mode_for_abstract_only_response() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["111"], mode="abstracts")
    )

    assert response.coverage_by_pmid == {"111": "abstract_only"}
    assert response.degraded_mode == "abstract_only"


@pytest.mark.asyncio
async def test_get_passages_dry_run_returns_estimate_without_text() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["111"], dry_run=True, full=True)
    )

    assert response.dry_run is True
    assert response.passages == []
    assert response.context_estimate.estimated_passages > 0
    assert response.context_estimate.estimated_chars > 0


@pytest.mark.asyncio
async def test_publication_passages_reports_failed_pmids() -> None:
    class EmptyPublicationService:
        async def export_publications_list(self, pmids, format, full):
            return {"documents": []}

    service = PublicationPassageService(EmptyPublicationService())
    response = await service.get_passages(PublicationPassageRequest(pmids=["1"]))

    assert response.coverage_by_pmid["1"] == "unknown"
    assert response.failed_pmids[0].pmid == "1"
    assert response.failed_pmids[0].reason == "No PubTator passages found"


@pytest.mark.asyncio
async def test_abstracts_mode_returns_only_title_and_abstract_passages() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.get_passages(
        PublicationPassageRequest(
            pmids=["111"],
            mode="abstracts",
            max_passages_per_pmid=10,
        )
    )

    assert [passage.section for passage in response.passages] == ["title", "abstract"]
    assert any(
        drop.reason == "section_filtered" and drop.section == "methods" for drop in response.dropped
    )
    assert any(
        drop.reason == "section_filtered" and drop.section == "table" for drop in response.dropped
    )


@pytest.mark.asyncio
async def test_full_abstract_mode_returns_all_title_and_abstract_passages() -> None:
    service = PublicationPassageService(LongStructuredAbstractService())

    response = await service.get_passages(
        PublicationPassageRequest(
            pmids=["15053041"],
            mode="full_abstract",
            max_passages_per_pmid=2,
        )
    )

    assert [passage.text for passage in response.passages] == [
        "Aortic stiffness title",
        "Background",
        "Methods",
        "Results",
        "Conclusion",
    ]
    assert all(passage.section in {"title", "abstract"} for passage in response.passages)
    assert not any(drop.reason == "max_passages_per_pmid_exceeded" for drop in response.dropped)
    assert any(
        drop.reason == "section_filtered" and drop.section == "methods" for drop in response.dropped
    )
    assert response.context_estimate.recommended_mode == "full_abstract"


@pytest.mark.asyncio
async def test_abstracts_mode_estimate_counts_only_title_and_abstract() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.estimate_context(
        PublicationContextEstimateRequest(
            pmids=["111"],
            mode="abstracts",
            max_passages_per_pmid=10,
        )
    )

    assert response.estimated_passages == 2
    assert response.sections_by_pmid["111"] == ["title", "abstract"]


@pytest.mark.asyncio
async def test_compute_publication_context_counts_sections_and_warns_large_output() -> None:
    service = PublicationPassageService(FakePublicationService())

    response = await service.estimate_context(
        PublicationContextEstimateRequest(pmids=["111"], full=True)
    )

    assert response.success is True
    assert response.estimated_passages == 4
    assert response.sections_by_pmid["111"] == ["title", "abstract", "methods", "table"]
    assert response.recommended_mode == "compact_passages"
    assert response.warning is not None


def test_publication_passage_request_constraints() -> None:
    with pytest.raises(ValidationError):
        PublicationPassageRequest(pmids=[])
    with pytest.raises(ValidationError):
        PublicationPassageRequest(pmids=[str(index) for index in range(26)])
    with pytest.raises(ValidationError):
        PublicationPassageRequest(pmids=["111"], max_passages_per_pmid=31)
    with pytest.raises(ValidationError):
        PublicationPassageRequest(pmids=["111"], max_chars=999)

    request = PublicationPassageRequest(pmids=["111"])

    assert request.mode == "compact_passages"
    assert request.full is False
    assert request.include_tables is True
    assert request.include_references is False


class BiocjsonGapService:
    """PubTator3 biocjson 400s (single) or silently drops (batch) PMID 39156164 (#247)."""

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []

    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        from pubtator_link.api.client import PubTatorAPIError

        self.calls.append((pmids, format))
        if format == "pubtator":
            docs = []
            for pmid in pmids:
                if pmid == "39156164":
                    docs.append({"pmid": pmid, "sections": {"t": "HNF1B title"}})
                    docs.append({"pmid": pmid, "sections": {"a": "HNF1B abstract"}})
            return {"export_data": {"documents": docs}}
        if pmids == ["39156164"]:
            raise PubTatorAPIError("PubTator3 API returned HTTP 400.", status_code=400)
        return {
            "documents": [
                {
                    "id": "42739594",
                    "passages": [{"infons": {"type": "abstract"}, "text": "Greek cohort"}],
                }
            ]
        }


@pytest.mark.asyncio
@pytest.mark.parametrize("pmids", [["39156164"], ["39156164", "42739594"]])
async def test_biocjson_gap_falls_back_to_pubtator_abstract(pmids: list[str]) -> None:
    service = PublicationPassageService(BiocjsonGapService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=pmids, mode="full_abstract")
    )

    assert response.success is True
    fallback = [p for p in response.passages if p.pmid == "39156164"]
    assert [p.text for p in fallback] == ["HNF1B title", "HNF1B abstract"]
    assert {p.source for p in fallback} == {"pubtator_abstract"}
    assert response.coverage_by_pmid["39156164"] == "abstract_only"
    assert response.coverage_reason_by_pmid["39156164"] == "biocjson_unavailable_pubtator_fallback"


@pytest.mark.asyncio
async def test_pmid_missing_from_both_exports_is_not_retrievable() -> None:
    class EmptyService:
        async def export_publications_list(self, pmids, format, full):
            return {"documents": []}

    response = await PublicationPassageService(EmptyService()).get_passages(
        PublicationPassageRequest(pmids=["1"])
    )

    assert response.coverage_by_pmid["1"] == "unknown"
    assert response.coverage_reason_by_pmid["1"] == "not_retrievable"


class ResultsAndTablesService:
    """Full text where RESULTS precede TABLE passages (#244)."""

    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        passages = [{"infons": {"section_type": "RESULTS"}, "text": f"R{i}"} for i in range(8)]
        passages += [{"infons": {"section_type": "TABLE"}, "text": f"T{i}"} for i in range(4)]
        passages += [{"infons": {"section_type": "REF"}, "text": f"ref{i}"} for i in range(5)]
        return {"documents": [{"id": "34622103", "passages": passages}]}


@pytest.mark.asyncio
async def test_explicit_sections_cap_per_section_so_tables_are_not_starved() -> None:
    service = PublicationPassageService(ResultsAndTablesService())

    response = await service.get_passages(
        PublicationPassageRequest(
            pmids=["34622103"], full=True, sections=["RESULTS", "TABLE"], max_passages_per_pmid=3
        )
    )

    texts = [p.text for p in response.passages]
    assert texts == ["R0", "R1", "R2", "T0", "T1", "T2"]
    assert response.truncated_sections == ["results", "table"]
    assert response.dropped_summary == {
        "max_passages_per_pmid_exceeded": {"results": 5, "table": 1},
        "reference_excluded": {"references": 5},
    }


@pytest.mark.asyncio
async def test_mcp_dump_lists_individual_drops_only_at_full_verbosity() -> None:
    service = PublicationPassageService(ResultsAndTablesService())
    request = PublicationPassageRequest(pmids=["34622103"], full=True, max_passages_per_pmid=2)

    standard = (await service.get_passages(request)).model_dump_mcp()
    full = (await service.get_passages(request)).model_dump_mcp(verbosity="full")

    assert standard["dropped"] == []
    assert standard["dropped_summary"]["max_passages_per_pmid_exceeded"] == {
        "results": 6,
        "table": 4,
    }
    assert len(full["dropped"]) == 15


@pytest.mark.asyncio
async def test_full_text_section_request_on_abstract_only_pmid_explains_why() -> None:
    # #239: a non-open-access PMID has only title/abstract; say so instead of "unknown".
    class AbstractOnlyService:
        async def export_publications_list(self, pmids, format, full):
            return {
                "documents": [
                    {
                        "id": "29058690",
                        "passages": [
                            {"infons": {"type": "title"}, "text": "Title"},
                            {"infons": {"type": "abstract"}, "text": "Abstract"},
                        ],
                    }
                ]
            }

    response = await PublicationPassageService(AbstractOnlyService()).get_passages(
        PublicationPassageRequest(
            pmids=["29058690"], full=True, sections=["RESULTS", "TABLE"], mode="section_text"
        )
    )

    assert response.coverage_reason_by_pmid["29058690"] == "full_text_not_available"
    # The tier must agree with the reason: we KNOW it is abstract-only, not "unknown".
    assert response.coverage_by_pmid["29058690"] == "abstract_only"
    assert response.degraded_mode == "abstract_only"
    assert len(response.warnings) == 1  # no "returned abstract-only passages" claim: none were
    assert "open access" in response.failed_pmids[0].reason
    assert any("full_abstract" in warning for warning in response.warnings)


@pytest.mark.asyncio
async def test_full_text_only_sections_fetch_full_text_without_full_flag() -> None:
    # #263: sections=["TABLE"] without full=True fetched abstracts only, then reported
    # "No PubTator passages found" -- a model read that as "zero tables".
    seen_full: list[bool] = []

    class AbstractOnlyService:
        async def export_publications_list(self, pmids, format, full):
            seen_full.append(full)
            return {
                "documents": [
                    {
                        "id": "23248578",
                        "passages": [
                            {"infons": {"type": "title"}, "text": "Title"},
                            {"infons": {"type": "abstract"}, "text": "Abstract"},
                        ],
                    }
                ]
            }

    response = await PublicationPassageService(AbstractOnlyService()).get_passages(
        PublicationPassageRequest(pmids=["23248578"], sections=["TABLE"])
    )

    assert seen_full == [True]
    assert response.coverage_reason_by_pmid["23248578"] == "full_text_not_available"
    assert "No PubTator passages found" not in response.failed_pmids[0].reason
    assert PublicationPassageRequest(pmids=["1"], sections=["ABSTRACT"]).full is False


class TwoAbstractsService:
    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        return {
            "export_data": {
                "documents": [
                    {
                        "id": pmid,
                        "passages": [
                            {"infons": {"section_type": "TITLE"}, "text": f"Title {pmid}"},
                            {"infons": {"section_type": "ABSTRACT"}, "text": "a" * 700},
                        ],
                    }
                    for pmid in pmids
                ]
            }
        }


@pytest.mark.asyncio
async def test_budget_dropped_abstract_is_truncated_for_budget_not_title_only() -> None:
    """#282: an abstract cut by max_chars must not read as 'the paper has no abstract'."""
    service = PublicationPassageService(TwoAbstractsService())

    response = await service.get_passages(
        PublicationPassageRequest(pmids=["1", "2"], mode="full_abstract", max_chars=1000)
    )

    assert response.coverage_reason_by_pmid["1"] == "abstract_fallback_used"
    assert response.coverage_reason_by_pmid["2"] == "truncated_for_budget"
    assert response.truncated_for_budget_pmids == ["2"]
    assert not response.failed_pmids
    assert any("max_chars" in warning and "2" in warning for warning in response.warnings)


class TwoTablesAndFiguresService:
    """BioC full text matching PMID 23248578: two tables (caption+body each) and two figures."""

    async def export_publications_list(self, pmids: list[str], format: str, full: bool):
        return {
            "documents": [
                {
                    "id": "23248578",
                    "infons": {"pmcid": "PMC3518823"},
                    "passages": [
                        {"infons": {"section_type": "TITLE", "type": "front"}, "text": "QB title"},
                        {
                            "infons": {
                                "section_type": "TABLE",
                                "type": "table_caption",
                                "id": "T1",
                            },
                            "text": "QB centroids performance compared with random subsets.",
                        },
                        {
                            "infons": {"section_type": "TABLE", "type": "table", "id": "T1"},
                            "text": "Thresholds Comparison Coverage% (SD) ...",
                        },
                        {
                            "infons": {
                                "section_type": "TABLE",
                                "type": "table_caption",
                                "id": "T2",
                            },
                            "text": "Performance of QB centroids tested on split halves.",
                        },
                        {
                            "infons": {"section_type": "TABLE", "type": "table", "id": "T2"},
                            "text": "Thresholds Comparison Coverage% (SD) ...",
                        },
                        {
                            "infons": {
                                "section_type": "FIG",
                                "type": "fig_title_caption",
                                "id": "F1",
                            },
                            "text": "Figure 1 title.",
                        },
                        {
                            "infons": {"section_type": "FIG", "type": "fig_caption", "id": "F1"},
                            "text": "Figure 1 caption.",
                        },
                        {
                            "infons": {"section_type": "FIG", "type": "fig_caption", "id": "F2"},
                            "text": "Figure 2 caption.",
                        },
                    ],
                }
            ]
        }


@pytest.mark.asyncio
async def test_table_passages_link_captions_bodies_and_report_counts() -> None:
    """#279: caption and body share table_index and distinguish part; counts reflect articles."""
    service = PublicationPassageService(TwoTablesAndFiguresService())

    response = await service.get_passages(
        PublicationPassageRequest(
            pmids=["23248578"], sections=["TABLE"], include_tables=True, mode="section_text"
        )
    )

    assert [(p.table_index, p.part) for p in response.passages] == [
        (1, "caption"),
        (1, "body"),
        (2, "caption"),
        (2, "body"),
    ]
    assert response.context_estimate.tables == 2
    assert response.context_estimate.figures == 2

    dumped = response.model_dump_mcp()
    assert dumped["context_estimate"]["tables"] == 2
    assert dumped["context_estimate"]["figures"] == 2
    assert [(p["table_index"], p["part"]) for p in dumped["passages"]] == [
        (1, "caption"),
        (1, "body"),
        (2, "caption"),
        (2, "body"),
    ]

    dry = await service.get_passages(
        PublicationPassageRequest(pmids=["23248578"], sections=["TABLE"], dry_run=True)
    )
    assert dry.context_estimate.tables == 2
    assert dry.context_estimate.figures == 2

    estimate = await service.estimate_context(
        PublicationContextEstimateRequest(pmids=["23248578"], sections=["TABLE"])
    )
    assert estimate.tables == 2
    assert estimate.figures == 2


@pytest.mark.asyncio
async def test_table_grouping_handles_unkeyed_footnotes_file_keys_and_conflicts() -> None:
    """Grouping works with BioC id, file, adjacent caption->body->footnote, and key conflicts."""

    class VariedTablesService:
        async def export_publications_list(self, pmids: list[str], format: str, full: bool):
            return {
                "documents": [
                    {
                        "id": "555",
                        "passages": [
                            {"infons": {"section_type": "ABSTRACT"}, "text": "Abstract"},
                            # Table 1: no id/file; caption -> body -> footnote
                            {
                                "infons": {"section_type": "TABLE", "type": "table_caption"},
                                "text": "T1 cap",
                            },
                            {
                                "infons": {"section_type": "TABLE", "type": "table"},
                                "text": "T1 body",
                            },
                            {
                                "infons": {"section_type": "TABLE", "type": "table_footnote"},
                                "text": "T1 note",
                            },
                            # Table 2: caption has id, body has file (no id)
                            {
                                "infons": {
                                    "section_type": "TABLE",
                                    "type": "table_caption",
                                    "id": "T2",
                                },
                                "text": "T2 cap",
                            },
                            {
                                "infons": {
                                    "section_type": "TABLE",
                                    "type": "table",
                                    "file": "t2.xml",
                                },
                                "text": "T2 body",
                            },
                            # Table 3 caption-only, then conflicting id Table 4 body-only
                            {
                                "infons": {
                                    "section_type": "TABLE",
                                    "type": "table_caption",
                                    "id": "T3",
                                },
                                "text": "T3 cap",
                            },
                            {
                                "infons": {
                                    "section_type": "TABLE",
                                    "type": "table",
                                    "id": "T4",
                                },
                                "text": "T4 body",
                            },
                        ],
                    }
                ]
            }

    response = await PublicationPassageService(VariedTablesService()).get_passages(
        PublicationPassageRequest(pmids=["555"], full=True, max_passages_per_pmid=20)
    )

    assert response.passages[0].table_index is None
    assert response.passages[0].part is None
    table_passages = [p for p in response.passages if p.section == "table"]
    assert [(p.table_index, p.part) for p in table_passages] == [
        (1, "caption"),
        (1, "body"),
        (1, "footnote"),
        (2, "caption"),
        (2, "body"),
        (3, "caption"),
        (4, "body"),
    ]
    assert response.context_estimate.tables == 4
    assert response.context_estimate.figures == 0


@pytest.mark.asyncio
async def test_table_counts_and_indices_survive_passage_and_char_caps() -> None:
    """Dropping table bodies under caps still reports true article table count and indices."""

    class LargeTableBodyService:
        async def export_publications_list(self, pmids: list[str], format: str, full: bool):
            return {
                "documents": [
                    {
                        "id": "777",
                        "passages": [
                            {
                                "infons": {
                                    "section_type": "TABLE",
                                    "type": "table_caption",
                                    "id": "T1",
                                },
                                "text": "Table 1 caption",
                            },
                            {
                                "infons": {"section_type": "TABLE", "type": "table", "id": "T1"},
                                "text": "X" * 1200,
                            },
                            {
                                "infons": {
                                    "section_type": "TABLE",
                                    "type": "table_caption",
                                    "id": "T2",
                                },
                                "text": "Table 2 caption",
                            },
                            {
                                "infons": {"section_type": "TABLE", "type": "table", "id": "T2"},
                                "text": "Table 2 body",
                            },
                        ],
                    }
                ]
            }

    response = await PublicationPassageService(LargeTableBodyService()).get_passages(
        PublicationPassageRequest(pmids=["777"], sections=["TABLE"], max_chars=1000)
    )

    assert response.context_estimate.tables == 2
    assert [(p.table_index, p.part) for p in response.passages] == [
        (1, "caption"),
        (2, "caption"),
        (2, "body"),
    ]


@pytest.mark.asyncio
async def test_mcp_sections_filter_accepts_case_insensitive_and_rejects_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#279: sections=['table'] is accepted on MCP passage tools; unknown labels stay rejected."""
    from fastmcp import Client

    import pubtator_link.mcp.tools.publications as publication_tools
    from pubtator_link.mcp.facade import create_pubtator_mcp

    passage_service = PublicationPassageService(TwoTablesAndFiguresService())

    async def fake_service() -> PublicationPassageService:
        return passage_service

    monkeypatch.setattr(publication_tools, "get_publication_passage_service", fake_service)
    mcp = create_pubtator_mcp(profile="full")

    async with Client(mcp) as client:
        passages_res = await client.call_tool(
            "get_publication_passages",
            {"pmids": ["23248578"], "sections": ["table"], "mode": "section_text"},
            raise_on_error=False,
        )
        estimate_res = await client.call_tool(
            "compute_publication_context",
            {"pmids": ["23248578"], "sections": ["table"]},
            raise_on_error=False,
        )
        bogus_res = await client.call_tool(
            "get_publication_passages",
            {"pmids": ["23248578"], "sections": ["__BOGUS__"]},
            raise_on_error=False,
        )

    assert passages_res.is_error is False
    assert passages_res.structured_content is not None
    assert passages_res.structured_content["context_estimate"]["tables"] == 2
    assert passages_res.structured_content["context_estimate"]["figures"] == 2
    assert [(p["table_index"], p["part"]) for p in passages_res.structured_content["results"]] == [
        (1, "caption"),
        (1, "body"),
        (2, "caption"),
        (2, "body"),
    ]

    assert estimate_res.is_error is False
    assert estimate_res.structured_content is not None
    assert estimate_res.structured_content["result"]["tables"] == 2
    assert estimate_res.structured_content["result"]["figures"] == 2

    assert bogus_res.is_error is True
    assert bogus_res.structured_content is not None
    assert bogus_res.structured_content["error_code"] == "invalid_input"
    assert "sections" in {
        entry["field"] for entry in bogus_res.structured_content.get("field_errors") or []
    }
