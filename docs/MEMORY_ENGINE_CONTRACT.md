# Sutryn Memory Engine Contract & Implementation (Issue #7 / SUT-06)

**Status:** Implemented in `backend/app/services/memory_engine.py` and `backend/app/api/memory.py` with active **SQLite FTS5 local retrieval** (`LocalSQLiteFTSMemoryEngine`), case-isolated **VideoDB adapter** (`VideoDBMemoryEngine`), and **Gemini multimodal adapter** (`GeminiMultimodalProvider` using official `google-genai` SDK). Without `GEMINI_API_KEY` / `VIDEODB_API_KEY`, the local FTS5 engine indexes genuine FFmpeg pixel-derived scene transitions and audio checks while truthfully reporting AI/VideoDB as unconfigured — never fabricating search results or clinical findings.

## End-to-End Target Workflow

```
Uploaded video (Issue #5)
  → FFmpeg frame/audio extraction + time-aligned MediaObservation rows (Issue #6)
  → Case-scoped MemoryEngine.ingest() / .index() (Issue #7)
  → POST /api/cases/{case_id}/memory/search { query, mode }
  → Clickable MemoryCitation { source_asset_id, start_ms, end_ms, excerpt_text }
  → Workspace selects source_asset_id & seeks HTMLVideoElement to start_ms / 1000
```

## Provider-Neutral Interface (`backend/app/services/memory_engine.py`)

Every adapter implements `MemoryEngine`:

| Method | Signature | Behavior |
| --- | --- | --- |
| `ingest` | `(case_id: UUID, asset_id: UUID, source_path: str) -> MemoryIndexStatus` | Register source media inside a **case-scoped** collection/partition (never a global shared collection). |
| `index` | `(case_id: UUID, asset_id: UUID) -> MemoryIndexStatus` | Trigger spoken/visual indexing (idempotent; resumes without duplicating spans). |
| `search` | `(case_id: UUID, query: str, mode: "spoken" \| "visual" \| "multimodal", limit: int = 10) -> MemorySearchResult` | Query only records belonging to `case_id`. Returns structured `ok`, `no_evidence_found`, `indexing_in_progress`, `not_configured`, or `provider_unavailable`. |
| `get_excerpt` | `(case_id: UUID, asset_id: UUID, start_ms: int, end_ms: int) -> MemoryCitation \| None` | Retrieve exact span excerpt and metadata for inspection. |
| `status` | `(case_id: UUID) -> MemoryIndexStatus` | Report active provider, enabled modalities, indexed asset IDs, and honest readiness state. |

## Citation & Truthfulness Invariants

Every `MemoryCitation` MUST include:
- `case_id` and `source_asset_id` — cross-case hits are forbidden.
- `start_ms` and `end_ms` — original source-recording millisecond offsets (never rewritten by sampling rate).
- `excerpt_text` — real provider-generated transcript or visual observation text.
- `modality` (`"spoken" | "visual" | "multimodal"`), `extraction_source`, `provider`, and `model_metadata`.
- `relevance_score: float | None` paired with `relevance_is_not_truth: bool = True` (a semantic score is retrieval relevance, never clinical proof).

Structured non-hit states:
- `not_configured`: no VideoDB credentials and no local observation index active.
- `indexing_in_progress`: indexing job is still running; do not pretend no evidence exists.
- `no_evidence_found`: index ran and found zero matching segments — phrasing must **never** claim the clinical event did not occur.
- `provider_unavailable`: upstream VideoDB/model timeout or auth failure (preserving ORION's retry/backoff patterns with explicit error disclosure).

## Planned Adapters for Issue #7 Execution

1. **Primary adapter (`VideoDBMemoryEngine`):** Activated only when `VIDEODB_API_KEY` is configured and verified via integration test. Creates one isolated VideoDB collection per `case_id` (fixing ORION's shared default collection), preserves timeout/backoff resilience, and maps returned `start`/`end` timestamps to `start_ms`/`end_ms`.
2. **Feasibility fallback (`LocalSQLiteFTSMemoryEngine`):** Per Issue #7's feasibility gate, if VideoDB credentials/service are unavailable, builds a genuine SQLite FTS5 full-text index strictly over real generated `MediaObservation` rows (transcript segments from real STT and/or real Gemini frame descriptions) — explicitly disclosing active modalities and never using a hardcoded query→timestamp map.

## Planned HTTP Endpoints (Issue #7)

- `POST /api/cases/{case_id}/memory/index` — index all validated/processed assets in `case_id`
- `GET /api/cases/{case_id}/memory/status` — returns `MemoryIndexStatus`
- `POST /api/cases/{case_id}/memory/search` — body `{ query, mode, limit }` → returns `MemorySearchResult`
- Clicking any returned `MemoryCitation` in `WorkspacePage` selects `source_asset_id` and calls `handleSeekMs(citation.start_ms)` (already wired on `VideoPlayer` in Issue #6).
