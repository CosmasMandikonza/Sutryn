from __future__ import annotations

"""
Case-scoped Memory Engine contract (Issue #7 / SUT-06).

Defines the provider-neutral interface for indexing processed surgical media,
searching source-linked evidence strictly within a single case, and returning
clickable citations that seek the original recording.

Implementation rules (Issue #7):
  - Every operation is strictly partitioned by `case_id` (no cross-case leakage).
  - Every citation carries `source_asset_id`, `start_ms`, `end_ms`, extraction
    provider/model metadata, and `relevance_is_not_truth = True`.
  - Missing credentials or unindexed cases return truthful structured states
    (`not_configured`, `indexing_in_progress`, `no_evidence_found`) — never
    hardcoded or fabricated search results.

Full adapters (VideoDB SDK adapter + local SQLite FTS5 fallback over real
transcripts/observations) will be implemented in Issue #7.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID


SearchMode = Literal["spoken", "visual", "multimodal"]
MemoryStatusState = Literal[
    "not_configured",
    "not_indexed",
    "indexing_in_progress",
    "indexed",
    "partial",
    "provider_unavailable",
    "failed",
]


@dataclass(frozen=True)
class MemoryCitation:
    """A single source-linked search hit that seeks the original case video."""

    case_id: UUID
    source_asset_id: UUID
    start_ms: int
    end_ms: int
    excerpt_text: str
    modality: Literal["spoken", "visual", "multimodal"]
    extraction_source: str
    provider: str
    model_metadata: str
    relevance_score: float | None = None
    # Explicit truthfulness invariant required by Issue #7
    relevance_is_not_truth: bool = True


@dataclass(frozen=True)
class MemorySearchResult:
    """Structured search outcome for a case-scoped query."""

    case_id: UUID
    query: str
    mode: SearchMode
    status: Literal["ok", "no_evidence_found", "indexing_in_progress", "not_configured", "provider_unavailable"]
    provider: str
    hits: list[MemoryCitation] = field(default_factory=list)
    message: str = ""


@dataclass(frozen=True)
class MemoryIndexStatus:
    """Case-scoped indexing status reported truthfully to the UI."""

    case_id: UUID
    state: MemoryStatusState
    provider: str
    enabled_modalities: list[str] = field(default_factory=list)
    indexed_asset_ids: list[UUID] = field(default_factory=list)
    message: str = ""


class MemoryEngine(ABC):
    """Provider-neutral contract for VideoDB or local FTS5 case memory."""

    @abstractmethod
    def ingest(self, case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus: ...

    @abstractmethod
    def index(self, case_id: UUID, asset_id: UUID) -> MemoryIndexStatus: ...

    @abstractmethod
    def search(
        self,
        case_id: UUID,
        query: str,
        mode: SearchMode = "multimodal",
        limit: int = 10,
    ) -> MemorySearchResult: ...

    @abstractmethod
    def get_excerpt(self, case_id: UUID, asset_id: UUID, start_ms: int, end_ms: int) -> MemoryCitation | None: ...

    @abstractmethod
    def status(self, case_id: UUID) -> MemoryIndexStatus: ...


class UnconfiguredMemoryEngine(MemoryEngine):
    """
    Default truthful MemoryEngine used until Issue #7 adapters and credentials are active.

    Never fabricates hits or claims an event did not occur.
    """

    def ingest(self, case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus:
        return self.status(case_id)

    def index(self, case_id: UUID, asset_id: UUID) -> MemoryIndexStatus:
        return self.status(case_id)

    def search(
        self,
        case_id: UUID,
        query: str,
        mode: SearchMode = "multimodal",
        limit: int = 10,
    ) -> MemorySearchResult:
        return MemorySearchResult(
            case_id=case_id,
            query=query,
            mode=mode,
            status="not_configured",
            provider="none",
            hits=[],
            message=(
                "Memory search is not configured yet (Issue #7). "
                "Configure VIDEODB_API_KEY or enable the local observation index in Issue #7."
            ),
        )

    def get_excerpt(self, case_id: UUID, asset_id: UUID, start_ms: int, end_ms: int) -> MemoryCitation | None:
        return None

    def status(self, case_id: UUID) -> MemoryIndexStatus:
        return MemoryIndexStatus(
            case_id=case_id,
            state="not_configured",
            provider="none",
            enabled_modalities=[],
            indexed_asset_ids=[],
            message="VideoDB / Memory search engine is not yet configured (Issue #7).",
        )
