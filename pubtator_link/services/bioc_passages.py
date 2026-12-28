"""BioC document extraction and table/figure structure helpers for passages."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, NamedTuple

from pubtator_link.models.publication_passages import PassagePart
from pubtator_link.models.review_rerag import normalize_section

SECTION_ALIASES = {
    "abstr": "abstract",
    "abstract": "abstract",
    "discuss": "discussion",
    "concl": "conclusion",
    "ref": "references",
    "references": "references",
    "table": "table",
    "table_caption": "table",
    "table_title_caption": "table",
    "table_title": "table",
    "table_body": "table",
    "table_footnote": "table",
    "table_foot": "table",
    "fig": "fig",
    "figure": "fig",
    "fig_caption": "fig",
    "fig_title_caption": "fig",
    "fig_title": "fig",
    "fig_footnote": "fig",
}


class StructureCounts(NamedTuple):
    """Distinct table and figure counts parsed from BioC documents."""

    tables: int = 0
    figures: int = 0


class ElementTracker:
    """Group BioC passages belonging to the same table or figure within one document."""

    def __init__(self) -> None:
        self.count = 0
        self._by_id: dict[str, int] = {}
        self._by_file: dict[str, int] = {}
        self._id_for: dict[int, str] = {}
        self._file_for: dict[int, str] = {}
        self._parts_for: dict[int, set[PassagePart]] = {}
        self._current: int | None = None

    def reset_run(self) -> None:
        """Break adjacency when a passage from another section appears."""
        self._current = None

    def assign(
        self,
        part: PassagePart,
        element_id: str | None,
        file_name: str | None,
    ) -> int:
        """Assign a 1-based table or figure index to this passage."""
        matched = self._match_existing(part, element_id, file_name)
        if matched is None:
            self.count += 1
            matched = self.count
            self._parts_for[matched] = set()
        self._record(matched, part, element_id, file_name)
        return matched

    def _match_existing(
        self,
        part: PassagePart,
        element_id: str | None,
        file_name: str | None,
    ) -> int | None:
        if element_id and element_id in self._by_id:
            return self._by_id[element_id]
        if file_name and file_name in self._by_file:
            return self._by_file[file_name]
        # Without a matching BioC key, a caption starts a new element while a body or
        # footnote attaches to the immediately preceding element unless keys conflict.
        if part == "caption" or self._current is None:
            return None
        current = self._current
        if element_id and current in self._id_for and self._id_for[current] != element_id:
            return None
        if file_name and current in self._file_for and self._file_for[current] != file_name:
            return None
        if part == "body" and "body" in self._parts_for[current]:
            return None
        return current

    def _record(
        self,
        index: int,
        part: PassagePart,
        element_id: str | None,
        file_name: str | None,
    ) -> None:
        self._current = index
        self._parts_for[index].add(part)
        if element_id:
            self._by_id[element_id] = index
            self._id_for.setdefault(index, element_id)
        if file_name:
            self._by_file[file_name] = index
            self._file_for.setdefault(index, file_name)


def normalize_publication_section(section: str) -> str:
    """Normalize PubTator section names with publication-specific aliases."""
    normalized = normalize_section(section)
    return SECTION_ALIASES.get(normalized, normalized)


def extract_documents(export_data: Any) -> list[dict[str, Any]]:
    export_mapping = _response_mapping(export_data)
    if export_mapping is None:
        return []

    nested_export_data = export_mapping.get("export_data")
    candidates: list[Any] = [
        export_mapping.get("documents"),
        nested_export_data.get("documents") if isinstance(nested_export_data, Mapping) else None,
    ]
    for candidate in candidates:
        if isinstance(candidate, list):
            return [document for document in candidate if isinstance(document, dict)]
    return []


def _response_mapping(response: Any) -> Mapping[str, Any] | None:
    if isinstance(response, Mapping):
        return response

    model_dump = getattr(response, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump()
        if isinstance(dumped, Mapping):
            return dumped

    return None


def section_from_passage(passage: dict[str, Any]) -> str:
    infons = passage.get("infons")
    if not isinstance(infons, dict):
        infons = {}

    for key in ("section_type", "section", "type", "passage_type"):
        value = infons.get(key) or passage.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    return "body"


def passage_part_from_bioc(passage: dict[str, Any]) -> PassagePart:
    """Classify a table or figure BioC passage as caption, body, or footnote."""
    infons = passage.get("infons")
    if not isinstance(infons, dict):
        infons = {}
    raw_type = string_or_none(
        infons.get("type") or infons.get("passage_type") or passage.get("type")
    )
    lowered = (raw_type or "").lower()
    if "caption" in lowered or "title" in lowered:
        return "caption"
    if "foot" in lowered:
        return "footnote"
    return "body"


def element_keys_from_bioc(passage: dict[str, Any]) -> tuple[str | None, str | None]:
    """Return normalized ``(element_id, file_name)`` keys from BioC passage infons."""
    infons = passage.get("infons")
    if not isinstance(infons, dict):
        return None, None
    raw_id = string_or_none(infons.get("id") or infons.get("table_id") or infons.get("label"))
    raw_file = string_or_none(infons.get("file"))
    return (raw_id.lower() if raw_id else None, raw_file.lower() if raw_file else None)


def pmid_from_document(document: dict[str, Any]) -> str | None:
    value = document.get("pmid") or document.get("id") or document.get("_id")
    if value is None:
        return None

    candidate = str(value).split("|", 1)[0]
    return candidate if candidate.isdigit() else None


def pmcid_from_document(document: dict[str, Any]) -> str | None:
    value = document.get("pmcid")
    infons = document.get("infons")
    if value is None and isinstance(infons, dict):
        value = infons.get("pmcid")
    return string_or_none(value)


def string_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
