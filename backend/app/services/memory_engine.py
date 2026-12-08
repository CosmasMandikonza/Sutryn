from __future__ import annotations

"""
Case-scoped Memory Engine implementations (Issue #7 / SUT-06).

Providers supported under one provider-neutral `MemoryEngine` contract:
  1. `LocalSQLiteFTSMemoryEngine` — genuine SQLite FTS5 full-text index built
     strictly over persisted, source-derived `MediaObservation` rows for a case
     (AI visual observations, real transcripts, FFmpeg pixel-derived scene
     transitions, and factual audio-track checks). Zero fabricated results,
     zero filename-derived events, strict `case_id` SQL partitioning.
  2. `VideoDBMemoryEngine` — real VideoDB SDK adapter (lazy-imported when
     `VIDEODB_API_KEY` is configured), using one isolated collection per
     `case_id` (fixing ORION's shared default collection) and bounded retry/backoff.
  3. `UnconfiguredMemoryEngine` — truthful fallback when explicitly instantiated
     without any index backend.

Truthfulness invariants:
  - Every citation carries `case_id`, `source_asset_id`, `start_ms`, `end_ms`,
    `excerpt_text`, `provider`, `model_metadata`, `model_generated`, and
    `relevance_is_not_truth = True`.
  - No-hit queries return `status="no_evidence_found"` without claiming the
    clinical event did not occur.
"""

import json
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlmodel import Field, Session, SQLModel, select

from app.config import get_settings
from app.evidence import (
    EVIDENCE_DETERMINISTIC,
    EVIDENCE_LIVE_MODEL,
    EVIDENCE_QA_FIXTURE,
    EVIDENCE_UNVERIFIED,
    classify_provider,
)
from app.models import MediaObservation, ProcessingJob, VideoAsset


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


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

# Only genuine content-derived observation modalities enter the FTS5 evidence index.
# Boilerplate per-frame extraction records (`video_frame`) and raw filenames are
# deliberately excluded so search never returns filename-derived or dummy hits.
INDEXABLE_MODALITIES: tuple[str, ...] = (
    "ai_observation",
    "transcript_segment",
    "scene_event",
    "audio_track",
)

_MODALITY_TO_SEARCH_MODALITY: dict[str, Literal["spoken", "visual", "multimodal"]] = {
    "ai_observation": "visual",
    "scene_event": "visual",
    "transcript_segment": "spoken",
    "audio_track": "spoken",
}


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
    model_generated: bool = False
    # Canonical provenance (app.evidence): live_model | deterministic | human | qa_fixture
    evidence_kind: str | None = None
    uncertainty_note: str | None = None
    artifact_url: str | None = None
    recording_filename: str | None = None
    relevance_score: float | None = None
    # Explicit truthfulness invariant required by Issue #7
    relevance_is_not_truth: bool = True


@dataclass(frozen=True)
class MemorySearchResult:
    """Structured search outcome for a case-scoped query."""

    case_id: UUID
    query: str
    mode: SearchMode
    status: Literal[
        "ok",
        "no_evidence_found",
        "not_indexed",
        "indexing_in_progress",
        "not_configured",
        "provider_unavailable",
    ]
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
    indexed_document_count: int = 0
    ai_observations_count: int = 0
    # Observations produced by test doubles / unconfiguted runs — NEVER AI citations.
    qa_fixture_count: int = 0
    # Legacy rows created before provenance was recorded — never promoted by a later key.
    unverified_count: int = 0
    deterministic_events_count: int = 0
    videodb_configured: bool = False
    gemini_configured: bool = False
    message: str = ""


class MemoryEngine(ABC):
    """Provider-neutral contract for VideoDB or local FTS5 case memory."""

    @abstractmethod
    def ingest(self, case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus: ...

    @abstractmethod
    def index(self, case_id: UUID, asset_id: UUID | None = None) -> MemoryIndexStatus: ...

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


# ---------------------------------------------------------------------------
# FTS5 DDL & safe query builder
# ---------------------------------------------------------------------------

_FTS_CREATE_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    observation_id UNINDEXED,
    case_id UNINDEXED,
    asset_id UNINDEXED,
    job_id UNINDEXED,
    modality UNINDEXED,
    start_ms UNINDEXED,
    end_ms UNINDEXED,
    provider UNINDEXED,
    model_metadata UNINDEXED,
    artifact_relative_path UNINDEXED,
    uncertainty_note UNINDEXED,
    content,
    tokenize='porter unicode61'
)
"""

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def ensure_memory_fts_table(session: Session) -> None:
    """Idempotently ensure the SQLite FTS5 virtual table exists on the bound engine."""
    session.exec(text(_FTS_CREATE_SQL))  # type: ignore[arg-type]
    session.commit()


_STOP_WORDS = {
    "the", "a", "an", "is", "are", "was", "were", "when", "did", "does", "do",
    "show", "me", "find", "get", "see", "moment", "moments", "time", "where",
    "in", "of", "to", "at", "on", "for", "with", "that", "this", "from", "and", "or",
}


def _extract_query_tokens(raw_query: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(raw_query)]
    if not tokens:
        return []
    meaningful = [t for t in tokens if t not in _STOP_WORDS and len(t) >= 2]
    terms = meaningful if meaningful else tokens
    return list(dict.fromkeys(terms))[:12]


def _build_fts_match_expression(raw_query: str) -> str | None:
    """
    Convert arbitrary user text into a safe FTS5 MATCH expression.

    Strict AND semantics across meaningful non-stopword tokens — the previous
    substring/OR fallback heuristic produced false positives (contract §3 defect)
    and has been REMOVED. When lexical matching finds nothing, semantic ranking
    (when a provider is configured) may surface candidates; otherwise the honest
    `no_evidence_found` state is returned.
    """
    unique = _extract_query_tokens(raw_query)
    if not unique:
        return None
    return " ".join(f'"{t}"' for t in unique)


# ---------------------------------------------------------------------------
# Provider-neutral semantic ranking (contract §3 retrieval requirement)
# ---------------------------------------------------------------------------


class ObservationEmbedding(SQLModel, table=True):
    """Persisted embedding keyed to one observation + provider/model/version."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    observation_id: UUID = Field(index=True)
    provider: str = Field(index=True)
    model: str
    dimension: int
    vector_json: str  # JSON list of floats
    version: str
    created_at: datetime = Field(default_factory=_utc_now)


class SemanticRanker(ABC):
    """Provider-neutral semantic candidate ranking over validated observations."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def rank(
        self,
        query_text: str,
        candidates: list[tuple[str, str]],
        case_id: UUID | None = None,
    ) -> Optional[list[tuple[str, float]]]:
        """
        Rank `(observation_id, text)` candidates against the query.
        Returns None when the provider cannot rank (caller falls back to lexical).
        Scores are retrieval relevance only — never clinical confidence.
        """


class NullSemanticRanker(SemanticRanker):
    """Default honest ranker: not configured; caller falls back to lexical mode."""

    @property
    def name(self) -> str:
        return "none"

    def is_configured(self) -> bool:
        return False

    def rank(
        self,
        query_text: str,
        candidates: list[tuple[str, str]],
        case_id: UUID | None = None,
    ) -> Optional[list[tuple[str, float]]]:
        return None


class GeminiEmbeddingRanker(SemanticRanker):
    """
    Gemini embeddings-based ranker (official google-genai SDK, gemini-embedding-001).

    Review corr. 2 fixes:
      - Document embeddings are CACHED/PERSISTED in ObservationEmbedding keyed by
        (observation_id, model, version) — cache hits never re-call the API;
        only cache misses are embedded in ONE bounded batch.
      - Vectors are validated (non-empty, consistent dimension) before use.
      - Any provider failure returns None so the caller falls back to lexical
        mode TRUTHFULLY (no fabricated nearest-neighbour results).
      - Live behavior remains untested until GEMINI_API_KEY exists; contract
        tests use an injected fake embedder (clearly not live proof).
    """

    EMBED_MODEL = "gemini-embedding-001"
    VERSION = "gemini-embedding-v1"
    MAX_BATCH = 32  # bounded embed requests per rank call

    def __init__(
        self,
        session: Session | None = None,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._session = session
        self._client_factory = client_factory

    @property
    def name(self) -> str:
        return "gemini_embeddings"

    def is_configured(self) -> bool:
        return bool(get_settings().gemini_api_key.strip()) or self._client_factory is not None

    def _client(self):
        settings = get_settings()
        api_key = settings.gemini_api_key.strip()
        if not api_key and self._client_factory is None:
            return None
        try:
            from google import genai  # type: ignore[import-not-found]
        except ImportError:
            return None
        return self._client_factory(api_key) if self._client_factory is not None else genai.Client(api_key=api_key)

    def _embed_texts(self, client, texts: list[str]) -> Optional[list[list[float]]]:
        if not texts:
            return []
        try:
            result = client.models.embed_content(model=self.EMBED_MODEL, contents=texts)
        except Exception:
            return None  # truthful provider failure -> lexical fallback
        embeddings = getattr(result, "embeddings", None)
        if not embeddings or len(embeddings) != len(texts):
            return None
        vectors = [list(e.values) for e in embeddings]
        dim = len(vectors[0]) if vectors else 0
        if dim == 0 or any(len(v) != dim for v in vectors):
            return None
        return vectors

    def rank(
        self,
        query_text: str,
        candidates: list[tuple[str, str]],
        case_id: UUID | None = None,
    ) -> Optional[list[tuple[str, float]]]:
        if not candidates:
            return None
        client = self._client()
        if client is None:
            return None

        # Bounded batch
        bounded = candidates[: self.MAX_BATCH]

        # Cache lookup keyed by (observation_id, model, version)
        vectors_by_id: dict[str, list[float]] = {}
        missing_ids: list[str] = []
        missing_texts: list[str] = []
        if self._session is not None:
            for obs_id, _text in bounded:
                row = self._session.exec(
                    select(ObservationEmbedding).where(
                        ObservationEmbedding.provider == self.name,
                        ObservationEmbedding.model == self.EMBED_MODEL,
                        ObservationEmbedding.version == self.VERSION,
                        ObservationEmbedding.observation_id == obs_id,
                    )
                ).first()
                if row:
                    try:
                        vec = json.loads(row.vector_json)
                        if isinstance(vec, list) and vec and all(isinstance(x, (int, float)) for x in vec):
                            vectors_by_id[obs_id] = vec
                            continue
                    except json.JSONDecodeError:
                        pass
                missing_ids.append(obs_id)
                missing_texts.append(dict(bounded)[obs_id])
        else:
            text_map = dict(bounded)
            for obs_id, _text in bounded:
                missing_ids.append(obs_id)
                missing_texts.append(text_map[obs_id])

        if missing_texts:
            texts = [query_text] + missing_texts
            vectors = self._embed_texts(client, texts)
            if vectors is None:
                return None  # truthful provider failure -> lexical fallback
            query_vec = vectors[0]
            for obs_id, vec in zip(missing_ids, vectors[1:]):
                vectors_by_id[obs_id] = vec
                # Persist document embedding keyed to observation + model + version
                if self._session is not None:
                    existing = self._session.exec(
                        select(ObservationEmbedding).where(
                            ObservationEmbedding.provider == self.name,
                            ObservationEmbedding.model == self.EMBED_MODEL,
                            ObservationEmbedding.version == self.VERSION,
                            ObservationEmbedding.observation_id == obs_id,
                        )
                    ).first()
                    if not existing and case_id is not None:
                        import uuid as _uuid

                        self._session.add(
                            ObservationEmbedding(
                                id=_uuid.uuid4(),
                                case_id=case_id,
                                observation_id=obs_id,
                                provider=self.name,
                                model=self.EMBED_MODEL,
                                dimension=len(vec),
                                vector_json=json.dumps(vec),
                                version=self.VERSION,
                            )
                        )
            if self._session is not None:
                self._session.commit()
        else:
            query_vec = None
            qv = self._embed_texts(client, [query_text])
            if qv is None:
                return None
            query_vec = qv[0]

        def cosine(a: list[float], b: list[float]) -> float:
            dot = sum(x * y for x, y in zip(a, b))
            na = sum(x * x for x in a) ** 0.5
            nb = sum(x * x for x in b) ** 0.5
            if na == 0 or nb == 0:
                return 0.0
            return dot / (na * nb)

        scored: list[tuple[str, float]] = []
        for obs_id, _text in bounded:
            vec = vectors_by_id.get(obs_id)
            if vec is None:
                continue
            scored.append((obs_id, round(cosine(query_vec, vec), 4)))
        if not scored:
            return None
        scored.sort(key=lambda pair: pair[1], reverse=True)
        # Similarity floor: scores below 0.05 are treated as no meaningful
        # semantic relationship (no arbitrary nearest result returned).
        scored = [s for s in scored if s[1] >= 0.05]
        return scored or None



class LocalSQLiteFTSMemoryEngine(MemoryEngine):
    """
    Genuine SQLite FTS5 full-text index over persisted, source-derived
    `MediaObservation` rows, strictly partitioned by `case_id`.

    An optional `semantic_ranker` (contract §3) provides provider-neutral
    candidate ranking over validated observations when configured; without one,
    lexical FTS5 matching alone is used and no-match queries return honest
    `no_evidence_found` (the substring false-positive heuristic was removed).
    """

    provider_name = "sqlite_fts5_local"

    def __init__(self, session: Session, semantic_ranker: SemanticRanker | None = None) -> None:
        self._session = session
        self._semantic_ranker = semantic_ranker
        ensure_memory_fts_table(session)

    def ingest(self, case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus:
        return self.index(case_id, asset_id)

    def index(self, case_id: UUID, asset_id: UUID | None = None) -> MemoryIndexStatus:
        """
        Synchronize FTS5 index rows from the latest completed ProcessingJob per asset
        in `case_id`. Idempotent: replaces prior index rows for that asset without
        creating duplicates.
        """
        ensure_memory_fts_table(self._session)

        asset_stmt = select(VideoAsset).where(VideoAsset.case_id == case_id)
        if asset_id is not None:
            asset_stmt = asset_stmt.where(VideoAsset.id == asset_id)
        assets = self._session.exec(asset_stmt).all()

        for asset in assets:
            # Remove stale index rows for this (case_id, asset_id) before re-indexing
            self._session.exec(  # type: ignore[arg-type]
                text("DELETE FROM memory_fts WHERE case_id = :cid AND asset_id = :aid").bindparams(
                    cid=str(case_id),
                    aid=str(asset.id),
                )
            )

            # Review corr. 4: the ACTIVE observation set for an asset combines
            # (a) validated temporal observations from the latest temporal job
            # (completed OR partial — partial jobs carry valid observations that
            # must not silently disappear) and (b) deterministic keyframes/scene/
            # audio events from the latest completed frames-mode job. Both are
            # indexed together; each job kind only supersedes its own kind, so no
            # stale contamination crosses pipelines.
            active_job_ids: list[UUID] = []

            latest_temporal = self._session.exec(
                select(ProcessingJob)
                .where(
                    ProcessingJob.case_id == case_id,
                    ProcessingJob.asset_id == asset.id,
                    ProcessingJob.mode == "temporal",
                    ProcessingJob.status.in_(("completed", "partial")),  # type: ignore[attr-defined]
                )
                .order_by(ProcessingJob.created_at.desc())
            ).first()
            if latest_temporal is not None:
                active_job_ids.append(latest_temporal.id)

            latest_frames = self._session.exec(
                select(ProcessingJob)
                .where(
                    ProcessingJob.case_id == case_id,
                    ProcessingJob.asset_id == asset.id,
                    ProcessingJob.mode == "frames",
                    ProcessingJob.status == "completed",
                )
                .order_by(ProcessingJob.created_at.desc())
            ).first()
            if latest_frames is not None:
                active_job_ids.append(latest_frames.id)

            if not active_job_ids:
                continue

            obs_rows = self._session.exec(
                select(MediaObservation)
                .where(
                    MediaObservation.case_id == case_id,
                    MediaObservation.asset_id == asset.id,
                    MediaObservation.job_id.in_(active_job_ids),  # type: ignore[attr-defined]
                )
                .order_by(MediaObservation.source_media_time_ms.asc())
            ).all()

            for obs in obs_rows:
                if obs.modality not in INDEXABLE_MODALITIES:
                    continue

                model_meta = obs.provider
                uncertainty_note = ""
                searchable_parts = [obs.summary]
                if obs.metadata_json:
                    try:
                        meta = json.loads(obs.metadata_json)
                        if isinstance(meta, dict):
                            if meta.get("model"):
                                model_meta = f"{obs.provider}/{meta['model']}"
                            if meta.get("uncertainty_note"):
                                uncertainty_note = str(meta["uncertainty_note"])
                            for list_key in ("visible_instruments", "visible_actions"):
                                vals = meta.get(list_key)
                                if isinstance(vals, list):
                                    searchable_parts.extend(str(v) for v in vals if v)
                            for str_key in ("anatomical_context", "supported_event_label"):
                                val = meta.get(str_key)
                                if val and str(val).lower() not in ("not_visible", "uncertain"):
                                    searchable_parts.append(str(val))
                    except json.JSONDecodeError:
                        pass

                indexed_content = " ".join(dict.fromkeys(p.strip() for p in searchable_parts if p and p.strip()))

                self._session.exec(  # type: ignore[arg-type]
                    text(
                        """
                        INSERT INTO memory_fts (
                            observation_id, case_id, asset_id, job_id, modality,
                            start_ms, end_ms, provider, model_metadata,
                            artifact_relative_path, uncertainty_note, content
                        ) VALUES (
                            :obs_id, :cid, :aid, :jid, :mod,
                            :start_ms, :end_ms, :prov, :model_meta,
                            :artifact_path, :uncertainty, :content
                        )
                        """
                    ).bindparams(
                        obs_id=str(obs.id),
                        cid=str(obs.case_id),
                        aid=str(obs.asset_id),
                        jid=str(obs.job_id),
                        mod=obs.modality,
                        start_ms=int(obs.source_media_time_ms),
                        end_ms=int(obs.end_media_time_ms),
                        prov=obs.provider,
                        model_meta=model_meta,
                        artifact_path=obs.artifact_relative_path or "",
                        uncertainty=uncertainty_note,
                        content=indexed_content,
                    )
                )

        self._session.commit()
        return self.status(case_id)

    def search(
        self,
        case_id: UUID,
        query: str,
        mode: SearchMode = "multimodal",
        limit: int = 10,
    ) -> MemorySearchResult:
        ensure_memory_fts_table(self._session)

        # Check if processing/indexing is currently in progress for this case
        running_job = self._session.exec(
            select(ProcessingJob)
            .where(
                ProcessingJob.case_id == case_id,
                ProcessingJob.status.in_(("queued", "running")),  # type: ignore[attr-defined]
            )
            .order_by(ProcessingJob.created_at.desc())
        ).first()
        if running_job is not None:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="indexing_in_progress",
                provider=self.provider_name,
                hits=[],
                message="A media processing job is currently running for this case. Retry search once complete.",
            )

        st = self.status(case_id)
        if st.indexed_document_count == 0:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="not_indexed",
                provider=self.provider_name,
                hits=[],
                message=(
                    "No indexed evidence exists for this case yet. Process a recording first to extract "
                    "source-derived scene events, audio checks, or AI observations."
                ),
            )

        query_tokens = _extract_query_tokens(query)
        match_expr = _build_fts_match_expression(query)
        if not match_expr:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="no_evidence_found",
                provider=self.provider_name,
                hits=[],
                message="Enter at least one searchable keyword.",
            )

        if mode == "visual":
            allowed_mods = ("ai_observation", "scene_event")
        elif mode == "spoken":
            allowed_mods = ("transcript_segment", "audio_track")
        else:
            allowed_mods = INDEXABLE_MODALITIES

        mod_placeholders = ", ".join(f":m{i}" for i in range(len(allowed_mods)))
        base_params: dict[str, object] = {
            "cid": str(case_id),
            "lim": max(1, min(limit, 50)),
        }
        for i, m in enumerate(allowed_mods):
            base_params[f"m{i}"] = m

        fts_sql = text(
            f"""
            SELECT
                f.observation_id, f.case_id, f.asset_id, f.modality,
                f.start_ms, f.end_ms, f.provider, f.model_metadata,
                f.artifact_relative_path, f.uncertainty_note, f.content,
                bm25(memory_fts) AS rank,
                m.evidence_kind
            FROM memory_fts f
            LEFT JOIN mediaobservation m ON replace(m.id,'-','') = replace(f.observation_id,'-','')
            WHERE memory_fts MATCH :q
              AND f.case_id = :cid
              AND f.modality IN ({mod_placeholders})
            ORDER BY rank ASC, CAST(f.start_ms AS INTEGER) ASC
            LIMIT :lim
            """
        )

        # Candidate pool for configured semantic ranking (case filter BEFORE
        # scoring). Review corr. 2: this pool is INDEPENDENT of the result limit
        # (bounded at 200 docs) so relevant late-timeline observations cannot be
        # omitted just because the lexical result limit is small.
        fts_sql_no_match = text(
            f"""
            SELECT
                f.observation_id, f.case_id, f.asset_id, f.modality,
                f.start_ms, f.end_ms, f.provider, f.model_metadata,
                f.artifact_relative_path, f.uncertainty_note, f.content,
                0.0 AS rank,
                m.evidence_kind
            FROM memory_fts f
            LEFT JOIN mediaobservation m ON replace(m.id,'-','') = replace(f.observation_id,'-','')
            WHERE f.case_id = :cid
              AND f.modality IN ({mod_placeholders})
            ORDER BY CAST(f.start_ms AS INTEGER) ASC
            LIMIT 200
            """
        )

        rows = self._session.exec(fts_sql.bindparams(q=match_expr, **base_params)).all()  # type: ignore[arg-type]

        # Contract §3: the substring/OR false-positive heuristic was REMOVED. When a
        # semantic ranker is configured, provider-neutral candidate ranking may
        # surface semantically-related validated observations (still strictly
        # case-scoped; case filter applied BEFORE scoring); otherwise no lexical
        # match returns the honest no_evidence_found state.
        semantic_scores: dict[str, float] = {}
        if not rows and self._semantic_ranker is not None and self._semantic_ranker.is_configured():
            semantic_rows = self._session.exec(fts_sql_no_match.bindparams(**base_params)).all()  # type: ignore[arg-type]
            if semantic_rows:
                candidates = [(str(r[0]), str(r[10])) for r in semantic_rows]
                ranked = self._semantic_ranker.rank(query, candidates, case_id=case_id)
                if ranked:
                    by_id = {str(r[0]): r for r in semantic_rows}
                    ordered: list[tuple[Any, float]] = []
                    for obs_id, score in ranked[: int(base_params["lim"])]:
                        r = by_id.get(obs_id)
                        if r is not None:
                            ordered.append((r, score))
                    rows = [pair[0] for pair in ordered]
                    semantic_scores = {pair[0][0]: pair[1] for pair in ordered}

        if not rows:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="no_evidence_found",
                provider=self.provider_name,
                hits=[],
                message=(
                    f'No matching evidence found for "{query}" in this case\'s indexed observations. '
                    "Absence of a search hit does not prove an event did not occur."
                ),
            )

        # Lookup recording filenames strictly within this case
        assets_by_id = {
            str(a.id): a.original_filename
            for a in self._session.exec(select(VideoAsset).where(VideoAsset.case_id == case_id)).all()
        }

        hits: list[MemoryCitation] = []
        for r in rows:
            obs_modality = str(r[3])
            aid_str = str(r[2])
            artifact_rel = str(r[8] or "")
            uncertainty = str(r[9] or "") or None
            obs_id_str = str(r[0])
            bm25_raw = float(r[11]) if r[11] is not None else 0.0
            # Convert SQLite BM25 (lower/more-negative is stronger) to bounded (0, 1] display score
            relevance = round(1.0 / (1.0 + max(0.0, 1.0 + bm25_raw)), 4)
            # PR #30 P0: provenance comes from the classified column; legacy rows
            # fall back to provider-based classification, never to "model" default.
            kind_raw = r[12] if len(r) > 12 else None
            evidence_kind = (
                str(kind_raw)
                if kind_raw
                else (
                    classify_provider(str(r[6]))
                    if obs_modality in ("ai_observation", "transcript_segment")
                    else EVIDENCE_DETERMINISTIC
                )
            )

            hits.append(
                MemoryCitation(
                    case_id=UUID(str(r[1])),
                    source_asset_id=UUID(aid_str),
                    start_ms=int(r[4]),
                    end_ms=int(r[5]),
                    excerpt_text=str(r[10]),
                    modality=_MODALITY_TO_SEARCH_MODALITY.get(obs_modality, "multimodal"),
                    extraction_source=obs_modality,
                    provider=str(r[6]),
                    model_metadata=str(r[7]),
                    model_generated=evidence_kind == EVIDENCE_LIVE_MODEL,
                    evidence_kind=evidence_kind,
                    uncertainty_note=uncertainty,
                    artifact_url=f"/media/{artifact_rel}" if artifact_rel else None,
                    recording_filename=assets_by_id.get(aid_str),
                    # Semantic scores (when present) override lexical BM25 display;
                    # both are retrieval relevance, never clinical confidence.
                    relevance_score=semantic_scores.get(obs_id_str, relevance),
                    relevance_is_not_truth=True,
                )
            )

        ranking_kind = "semantic" if semantic_scores else "lexical"
        return MemorySearchResult(
            case_id=case_id,
            query=query,
            mode=mode,
            status="ok",
            provider=self.provider_name,
            hits=hits,
            message=(
                f"Retrieved {len(hits)} source-linked citation(s) via {ranking_kind} ranking over the "
                "SQLite FTS5 case index. Relevance is not clinical confirmation."
            ),
        )

    def get_excerpt(self, case_id: UUID, asset_id: UUID, start_ms: int, end_ms: int) -> MemoryCitation | None:
        obs = self._session.exec(
            select(MediaObservation)
            .where(
                MediaObservation.case_id == case_id,
                MediaObservation.asset_id == asset_id,
                MediaObservation.source_media_time_ms >= start_ms,
                MediaObservation.source_media_time_ms <= end_ms,
            )
            .order_by(MediaObservation.source_media_time_ms.asc())
        ).first()
        if not obs:
            return None
        asset = self._session.get(VideoAsset, asset_id)
        excerpt_kind = obs.evidence_kind or (
            classify_provider(obs.provider)
            if obs.modality in ("ai_observation", "transcript_segment")
            else EVIDENCE_DETERMINISTIC
        )
        return MemoryCitation(
            case_id=obs.case_id,
            source_asset_id=obs.asset_id,
            start_ms=obs.source_media_time_ms,
            end_ms=obs.end_media_time_ms,
            excerpt_text=obs.summary,
            modality=_MODALITY_TO_SEARCH_MODALITY.get(obs.modality, "multimodal"),
            extraction_source=obs.modality,
            provider=obs.provider,
            model_metadata=obs.provider,
            model_generated=excerpt_kind == EVIDENCE_LIVE_MODEL,
            evidence_kind=excerpt_kind,
            artifact_url=f"/media/{obs.artifact_relative_path}" if obs.artifact_relative_path else None,
            recording_filename=asset.original_filename if asset and asset.case_id == case_id else None,
            relevance_score=None,
            relevance_is_not_truth=True,
        )

    def status(self, case_id: UUID) -> MemoryIndexStatus:
        ensure_memory_fts_table(self._session)
        settings = get_settings()
        videodb_cfg = bool(settings.videodb_api_key.strip())
        gemini_cfg = bool(settings.gemini_api_key.strip())

        running_job = self._session.exec(
            select(ProcessingJob).where(
                ProcessingJob.case_id == case_id,
                ProcessingJob.status.in_(("queued", "running")),  # type: ignore[attr-defined]
            )
        ).first()

        rows = self._session.exec(  # type: ignore[arg-type]
            text(
                "SELECT asset_id, modality FROM memory_fts WHERE case_id = :cid"
            ).bindparams(cid=str(case_id))
        ).all()

        asset_ids = sorted({UUID(str(r[0])) for r in rows}, key=str)
        modalities = sorted({str(r[1]) for r in rows})
        # PR #30 P0: AI citations count ONLY provably live-model observations.
        # QA-fixture output (test doubles, unconfigured runs) is counted separately
        # and never presented as model evidence. UUID storage differs between the
        # ORM table (dashless CHAR(32)) and memory_fts rows (dashed str(UUID)),
        # so comparisons are normalized with replace().
        kind_rows = self._session.exec(  # type: ignore[arg-type]
            text(
                "SELECT evidence_kind FROM mediaobservation "
                "WHERE replace(case_id,'-','') = :cid32 "
                "AND modality IN ('ai_observation', 'transcript_segment')"
            ).bindparams(cid32=str(case_id).replace("-", ""))
        ).all()
        ai_count = sum(1 for r in kind_rows if str(r[0]) == EVIDENCE_LIVE_MODEL)
        qa_count = sum(1 for r in kind_rows if str(r[0]) == EVIDENCE_QA_FIXTURE)
        unv_count = sum(1 for r in kind_rows if str(r[0]) == EVIDENCE_UNVERIFIED)
        det_count = len(rows) - ai_count - qa_count - unv_count
        if det_count < 0:
            det_count = 0

        if running_job is not None:
            state: MemoryStatusState = "indexing_in_progress"
            msg = "Processing/indexing is currently running for this case."
        elif len(rows) == 0:
            state = "not_indexed"
            msg = (
                "No observations indexed yet. Process a recording to build the local SQLite FTS5 "
                "evidence index."
            )
        else:
            state = "indexed" if ai_count > 0 else "partial"
            qa_note = ""
            if qa_count > 0:
                qa_note += f" {qa_count} QA-fixture observation(s) are present and are NOT counted as AI evidence."
            if unv_count > 0:
                qa_note += f" {unv_count} legacy observation(s) remain UNVERIFIED and are NOT counted as AI evidence."
            if ai_count > 0:
                msg = (
                    f"SQLite FTS5 index active: {ai_count} live-model observation(s) and "
                    f"{det_count} deterministic media event(s) across {len(asset_ids)} recording(s)."
                    + qa_note
                )
            else:
                msg = (
                    f"SQLite FTS5 local index active over {det_count} deterministic media event(s) "
                    f"(FFmpeg scene transitions & audio checks) across {len(asset_ids)} recording(s). "
                    "Gemini/VideoDB keys are not configured — no live AI descriptions are counted as evidence."
                    + qa_note
                )

        return MemoryIndexStatus(
            case_id=case_id,
            state=state,
            provider=self.provider_name,
            enabled_modalities=modalities,
            indexed_asset_ids=asset_ids,
            indexed_document_count=len(rows),
            ai_observations_count=ai_count,
            qa_fixture_count=qa_count,
            unverified_count=unv_count,
            deterministic_events_count=det_count,
            videodb_configured=videodb_cfg,
            gemini_configured=gemini_cfg,
            message=msg,
        )


# ---------------------------------------------------------------------------
# 2. VideoDB Memory Engine Adapter (case-isolated collection, retry/backoff)
# ---------------------------------------------------------------------------


class VideoDBMemoryEngine(MemoryEngine):
    """
    Case-scoped VideoDB adapter (Issue #7).

    Fixes ORION's shared default-collection leakage by mapping each `case_id`
    to its own VideoDB collection (`sutryn-case-{case_id}`) and preserves
    bounded retry/backoff on provider timeouts/errors.
    """

    provider_name = "videodb"

    def __init__(self, session: Session, max_retries: int = 2) -> None:
        self._session = session
        self._max_retries = max_retries

    def _connect(self):
        settings = get_settings()
        api_key = settings.videodb_api_key.strip()
        if not api_key:
            return None, "VIDEODB_API_KEY is not configured."
        try:
            import videodb  # type: ignore[import-not-found]
        except ImportError:
            return None, "VIDEODB_API_KEY is set, but `videodb` SDK is not installed (`pip install videodb`)."
        try:
            conn = videodb.connect(api_key=api_key)
            return conn, None
        except Exception as exc:
            return None, f"VideoDB connection failed: {exc}"

    def _get_or_create_case_collection(self, conn, case_id: UUID):
        coll_name = f"sutryn-case-{case_id}"
        for coll in conn.get_collections():
            if getattr(coll, "name", None) == coll_name:
                return coll
        return conn.create_collection(name=coll_name, description=f"Sutryn isolated case {case_id}")

    def ingest(self, case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus:
        conn, err = self._connect()
        if err or conn is None:
            return self._unavailable_status(case_id, err or "VideoDB unavailable")
        last_err: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                coll = self._get_or_create_case_collection(conn, case_id)
                video = coll.upload(file_path=source_path, name=str(asset_id))
                try:
                    video.index_spoken_words()
                except Exception:
                    pass
                try:
                    video.index_scenes()
                except Exception:
                    pass
                return self.status(case_id)
            except Exception as exc:
                last_err = exc
                if attempt < self._max_retries:
                    time.sleep(0.5 * (2**attempt))
        return self._unavailable_status(case_id, f"VideoDB ingest failed: {last_err}")

    def index(self, case_id: UUID, asset_id: UUID | None = None) -> MemoryIndexStatus:
        conn, err = self._connect()
        if err or conn is None:
            return self._unavailable_status(case_id, err or "VideoDB unavailable")
        return self.status(case_id)

    def search(
        self,
        case_id: UUID,
        query: str,
        mode: SearchMode = "multimodal",
        limit: int = 10,
    ) -> MemorySearchResult:
        conn, err = self._connect()
        if err or conn is None:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="provider_unavailable" if get_settings().videodb_api_key.strip() else "not_configured",
                provider=self.provider_name,
                hits=[],
                message=err or "VideoDB is unavailable.",
            )

        try:
            coll = self._get_or_create_case_collection(conn, case_id)
            raw_res = coll.search(query=query)
            shots = raw_res.get_shots() if hasattr(raw_res, "get_shots") else []
        except Exception as exc:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="provider_unavailable",
                provider=self.provider_name,
                hits=[],
                message=f"VideoDB search error: {exc}",
            )

        if not shots:
            return MemorySearchResult(
                case_id=case_id,
                query=query,
                mode=mode,
                status="no_evidence_found",
                provider=self.provider_name,
                hits=[],
                message=(
                    f'No matching VideoDB evidence found for "{query}" in case {case_id}. '
                    "Absence of a match does not mean an event did not occur."
                ),
            )

        assets = self._session.exec(select(VideoAsset).where(VideoAsset.case_id == case_id)).all()
        assets_by_id = {str(a.id): a for a in assets}

        hits: list[MemoryCitation] = []
        for shot in shots[:limit]:
            video_name = str(getattr(shot, "video_title", "") or getattr(shot, "video_id", ""))
            matched_asset = assets_by_id.get(video_name)
            if not matched_asset:
                continue
            start_ms = int(round(float(getattr(shot, "start", 0.0)) * 1000))
            end_ms = int(round(float(getattr(shot, "end", 0.0)) * 1000))
            hits.append(
                MemoryCitation(
                    case_id=case_id,
                    source_asset_id=matched_asset.id,
                    start_ms=start_ms,
                    end_ms=max(start_ms, end_ms),
                    excerpt_text=str(getattr(shot, "text", "") or "VideoDB matched segment"),
                    modality="spoken" if mode == "spoken" else "visual",
                    extraction_source="videodb_shot",
                    provider=self.provider_name,
                    model_metadata="videodb",
                    model_generated=True,
                    evidence_kind=EVIDENCE_LIVE_MODEL,
                    recording_filename=matched_asset.original_filename,
                    relevance_score=float(getattr(shot, "search_score", 0.0)) if hasattr(shot, "search_score") else None,
                    relevance_is_not_truth=True,
                )
            )

        return MemorySearchResult(
            case_id=case_id,
            query=query,
            mode=mode,
            status="ok" if hits else "no_evidence_found",
            provider=self.provider_name,
            hits=hits,
            message=f"Retrieved {len(hits)} VideoDB citation(s). Relevance is not clinical truth.",
        )

    def get_excerpt(self, case_id: UUID, asset_id: UUID, start_ms: int, end_ms: int) -> MemoryCitation | None:
        return LocalSQLiteFTSMemoryEngine(self._session).get_excerpt(case_id, asset_id, start_ms, end_ms)

    def status(self, case_id: UUID) -> MemoryIndexStatus:
        settings = get_settings()
        conn, err = self._connect()
        if err or conn is None:
            return self._unavailable_status(case_id, err or "VideoDB not configured")
        return MemoryIndexStatus(
            case_id=case_id,
            state="indexed",
            provider=self.provider_name,
            enabled_modalities=["spoken", "visual"],
            videodb_configured=True,
            gemini_configured=bool(settings.gemini_api_key.strip()),
            message=f"VideoDB connected for isolated collection sutryn-case-{case_id}.",
        )

    def _unavailable_status(self, case_id: UUID, reason: str) -> MemoryIndexStatus:
        settings = get_settings()
        has_key = bool(settings.videodb_api_key.strip())
        return MemoryIndexStatus(
            case_id=case_id,
            state="provider_unavailable" if has_key else "not_configured",
            provider=self.provider_name,
            enabled_modalities=[],
            videodb_configured=has_key,
            gemini_configured=bool(settings.gemini_api_key.strip()),
            message=reason,
        )


# ---------------------------------------------------------------------------
# 3. UnconfiguredMemoryEngine (explicit truthful stub for contract tests)
# ---------------------------------------------------------------------------


class UnconfiguredMemoryEngine(MemoryEngine):
    """Explicit unconfigured stub that never fabricates search hits."""

    def ingest(self, case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus:
        return self.status(case_id)

    def index(self, case_id: UUID, asset_id: UUID | None = None) -> MemoryIndexStatus:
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
            message="Memory search engine is not configured.",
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
            message="Memory search engine is not configured.",
        )


def get_memory_engine(session: Session, preferred_provider: str | None = None) -> MemoryEngine:
    """
    Resolve the active case-scoped MemoryEngine.

    - If `preferred_provider == "videodb"`, returns `VideoDBMemoryEngine` directly
      (so callers can observe explicit `not_configured` / `provider_unavailable`).
    - If `VIDEODB_API_KEY` is configured and `videodb` SDK is installed, uses `VideoDBMemoryEngine`.
    - Otherwise defaults to `LocalSQLiteFTSMemoryEngine` over genuine persisted observations.
    """
    if preferred_provider == "videodb":
        return VideoDBMemoryEngine(session)
    if preferred_provider == "local":
        return LocalSQLiteFTSMemoryEngine(session)

    settings = get_settings()
    if settings.videodb_api_key.strip():
        try:
            import videodb  # type: ignore[import-not-found]  # noqa: F401

            return VideoDBMemoryEngine(session)
        except ImportError:
            pass

    # Review corr. 2: wire the configured semantic ranker into the local engine
    # (GeminiEmbeddingRanker when GEMINI_API_KEY is set; lexical-only otherwise).
    if settings.gemini_api_key.strip():
        return LocalSQLiteFTSMemoryEngine(
            session, semantic_ranker=GeminiEmbeddingRanker(session=session)
        )
    return LocalSQLiteFTSMemoryEngine(session)
