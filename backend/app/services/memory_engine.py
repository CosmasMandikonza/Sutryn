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
import math
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from sqlalchemy import text
from sqlmodel import Session, select

from app.config import get_settings
from app.models import MediaObservation, ProcessingJob, VideoAsset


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


def _build_fts_match_expression(raw_query: str, operator: Literal["AND", "OR"] = "AND") -> str | None:
    """
    Convert arbitrary user text into a safe FTS5 MATCH expression.

    - `operator="AND"` enforces strict precision across all meaningful tokens.
    - `operator="OR"` is used ONLY as a controlled secondary pass for natural-language
      sentences (>= 4 meaningful tokens) paired with a >= 2 distinct token overlap check.
    """
    unique = _extract_query_tokens(raw_query)
    if not unique:
        return None
    joiner = " " if operator == "AND" else " OR "
    return joiner.join(f'"{t}"' for t in unique)


# ---------------------------------------------------------------------------
# 1. Local SQLite FTS5 Memory Engine (working zero-credential local index)
# ---------------------------------------------------------------------------


class LocalSQLiteFTSMemoryEngine(MemoryEngine):
    """
    Genuine SQLite FTS5 full-text index over persisted, source-derived
    `MediaObservation` rows, strictly partitioned by `case_id`.
    """

    provider_name = "sqlite_fts5_local"

    def __init__(self, session: Session) -> None:
        self._session = session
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

            latest_completed = self._session.exec(
                select(ProcessingJob)
                .where(
                    ProcessingJob.case_id == case_id,
                    ProcessingJob.asset_id == asset.id,
                    ProcessingJob.status == "completed",
                )
                .order_by(ProcessingJob.created_at.desc())
            ).first()
            if latest_completed is None:
                continue

            obs_rows = self._session.exec(
                select(MediaObservation)
                .where(
                    MediaObservation.case_id == case_id,
                    MediaObservation.asset_id == asset.id,
                    MediaObservation.job_id == latest_completed.id,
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
        match_expr = _build_fts_match_expression(query, operator="AND")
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
                observation_id, case_id, asset_id, modality,
                start_ms, end_ms, provider, model_metadata,
                artifact_relative_path, uncertainty_note, content,
                bm25(memory_fts) AS rank
            FROM memory_fts
            WHERE memory_fts MATCH :q
              AND case_id = :cid
              AND modality IN ({mod_placeholders})
            ORDER BY rank ASC, CAST(start_ms AS INTEGER) ASC
            LIMIT :lim
            """
        )

        rows = self._session.exec(fts_sql.bindparams(q=match_expr, **base_params)).all()  # type: ignore[arg-type]

        # Natural-language fallback ONLY for sentences with >= 4 meaningful tokens,
        # requiring at least 60% of distinct meaningful query tokens (min 3 for 5-token
        # sentences) so unrelated negative phrasing never triggers false positives.
        if not rows and len(query_tokens) >= 4:
            or_expr = _build_fts_match_expression(query, operator="OR")
            if or_expr:
                min_overlap = max(2, math.ceil(len(query_tokens) * 0.6))
                candidate_rows = self._session.exec(fts_sql.bindparams(q=or_expr, **base_params)).all()  # type: ignore[arg-type]
                filtered = []
                for r in candidate_rows:
                    doc_lower = str(r[10]).lower()
                    matched_terms = sum(1 for tok in query_tokens if tok[:4] in doc_lower)
                    if matched_terms >= min_overlap:
                        filtered.append(r)
                rows = filtered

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
            bm25_raw = float(r[11]) if r[11] is not None else 0.0
            # Convert SQLite BM25 (lower/more-negative is stronger) to bounded (0, 1] display score
            relevance = round(1.0 / (1.0 + max(0.0, 1.0 + bm25_raw)), 4)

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
                    model_generated=obs_modality in ("ai_observation", "transcript_segment"),
                    uncertainty_note=uncertainty,
                    artifact_url=f"/media/{artifact_rel}" if artifact_rel else None,
                    recording_filename=assets_by_id.get(aid_str),
                    relevance_score=relevance,
                    relevance_is_not_truth=True,
                )
            )

        return MemorySearchResult(
            case_id=case_id,
            query=query,
            mode=mode,
            status="ok",
            provider=self.provider_name,
            hits=hits,
            message=(
                f"Retrieved {len(hits)} source-linked citation(s) from SQLite FTS5 index. "
                "Relevance score indicates lexical match, not clinical confirmation."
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
            model_generated=obs.modality in ("ai_observation", "transcript_segment"),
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
        ai_count = sum(1 for r in rows if str(r[1]) in ("ai_observation", "transcript_segment"))
        det_count = len(rows) - ai_count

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
            if ai_count > 0:
                msg = (
                    f"SQLite FTS5 index active: {ai_count} model-generated observation(s) and "
                    f"{det_count} deterministic media event(s) across {len(asset_ids)} recording(s)."
                )
            else:
                msg = (
                    f"SQLite FTS5 local index active over {det_count} deterministic media event(s) "
                    f"(FFmpeg scene transitions & audio checks) across {len(asset_ids)} recording(s). "
                    "Gemini/VideoDB keys are not configured — no AI descriptions or spoken transcripts indexed."
                )

        return MemoryIndexStatus(
            case_id=case_id,
            state=state,
            provider=self.provider_name,
            enabled_modalities=modalities,
            indexed_asset_ids=asset_ids,
            indexed_document_count=len(rows),
            ai_observations_count=ai_count,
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
    return LocalSQLiteFTSMemoryEngine(session)
