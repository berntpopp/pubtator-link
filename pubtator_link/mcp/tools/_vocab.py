"""Closed vocabularies for PubTator3 search/filter arguments, declared as enums.

These filters are CASE-SENSITIVE upstream: a capitalization miss ('review', 'ABSTRACT') matches
nothing rather than erroring, which is the silent-empty-filter bug the Tool-Schema Documentation
Standard (S4) exists to prevent. Declaring the accepted vocabulary as a ``Literal`` makes pydantic
reject an out-of-set value with ``invalid_input`` instead of returning a confident empty result.

Every member below was verified to return results against the live PubTator3 API, so the schema is
a subset of what the runtime accepts (never a superset — a schema wider than the runtime would
re-introduce exactly the silent-empty it is meant to kill).
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field

from pubtator_link.mcp.argument_aliases import ARTICLE_ID_PATTERN
from pubtator_link.models.literature_graph import PMID_PATTERN

# PubTator3 search `sections` filter — lowercase section labels.
SearchSection = Literal["title", "abstract", "introduction", "methods", "results", "discussion"]


# BioC passage section labels get_publication_passages / compute_publication_context filter on.
# Accept any case from callers while advertising the canonical uppercase BioC enum so an
# out-of-set value is still rejected instead of silently returning zero passages (S4, #279).
def _upper_section(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


PassageSection = Annotated[
    Literal[
        "TITLE",
        "ABSTRACT",
        "INTRO",
        "METHODS",
        "RESULTS",
        "DISCUSS",
        "CONCL",
        "FIG",
        "TABLE",
        "REF",
    ],
    BeforeValidator(_upper_section),
]

# PubMed publication types PubTator3 indexes — Title-Case.
PublicationType = Literal[
    "Review",
    "Journal Article",
    "Meta-Analysis",
    "Systematic Review",
    "Guideline",
    "Practice Guideline",
    "Clinical Trial",
    "Randomized Controlled Trial",
    "Comparative Study",
    "Case Reports",
    "Letter",
    "Editorial",
    "Observational Study",
    "Multicenter Study",
    "Clinical Study",
    "Validation Study",
    "Retracted Publication",
]

# Every PMID tool input advertises exactly what normalize_pmid accepts. Schema-only: the tools
# enforce it via merge_pmids / the request models, which keep the one field-named PMID error.
Pmid = Annotated[str, Field(json_schema_extra={"pattern": PMID_PATTERN})]
# Entry-point article input: a PMID, or a PMCID/DOI that resolve_pmids converts (router #319).
ArticleId = Annotated[str, Field(json_schema_extra={"pattern": ARTICLE_ID_PATTERN})]

# PubTator3 entity ID (`@<TYPE>_<id>`, e.g. @GENE_BRCA1). An unshaped value would AND-join into the
# query and silently match nothing, so reject it instead (S4).
PubTatorEntityId = Annotated[str, Field(pattern=r"^@[A-Z]+_\S+$")]
