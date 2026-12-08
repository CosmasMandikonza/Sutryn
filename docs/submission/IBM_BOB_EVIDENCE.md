# SUTRYN — IBM Bob Development Evidence & Accurate Tool Provenance

**Purpose:** Transparent, verifiable engineering record for the IBM AI Builders Challenge judges documenting exact IBM Bob contributions alongside subsequent Z.ai development after IBM Bob trial credits ended. **No tool usage is misrepresented.**

---

## 0. Verification Status of This Document (added 2026-12-08)

This document records **founder-reported** tool usage per milestone; the
per-commit table below is accurate as a record of **which work happened
when** (git history is the verifiable part). Git history alone cannot
prove which AI tool produced any given commit. The characterization of
IBM Bob's role is therefore founder-reported context, not a
repository-established fact, and the question of whether the Bob trial +
Z.ai continuation satisfies the challenge's primary-tool rule remains an
**open organizer question** (SUBMISSION_CHECKLIST item 6). No statement in
this document should be read as claiming organizer confirmation.

---

## 1. Exact Git & PR Attribution Timeline

| Stage | Commit / PR | Primary Tool Used | Concrete Technical Work Delivered |
| --- | --- | --- | --- |
| **Milestone 1 Core Foundation** | `3eadbff` ([PR #19](https://github.com/CosmasMandikonza/Sutryn/pull/19)) | **IBM Bob** | Scaffolded full-stack FastAPI + SQLModel SQLite backend (`cases.py`, `upload.py`, `health.py`, `storage.py`, `models.py`, `schemas.py`, `db.py`) and React 19 + TypeScript + Vite + Tailwind v4 frontend (`LandingPage`, `CasesPage`, `NewCasePage`, `WorkspacePage`, `UploadZone`, `VideoPlayer`, `api.ts`, `types.ts`) plus initial pytest suite (`test_cases_api.py`, `test_upload.py`). |
| **Milestone 1 Hardening** | `0d36c6a` ([PR #19](https://github.com/CosmasMandikonza/Sutryn/pull/19)) | **IBM Bob** | Replaced in-memory upload buffering with bounded 8 MiB chunked streaming (`save_upload_chunked`), added real FFprobe media validation (`media_validator.py`), real HTTP 206 byte-range streaming (`FileResponse`), real FFmpeg MP4 fixtures (`sutryn_sim_A_8s.mp4`, `sutryn_sim_B_15s.mp4`), and expanded backend tests to 24 passing tests. |
| **PR #19 Final Fixes (Initiated)** | Uncommitted working-tree edits recovered from `Downloads/Sutryn` | **IBM Bob** *(credits expired mid-task)* | Drafted `validation_failed` branch in `UploadZone.tsx` (blocking false-success navigation on `asset.status === "failed"`) and `test_oversized_upload_returns_413_and_no_partial_file` in `test_upload.py`. |
| **PR #19 Verification & Completion** | `65b4ce8` ([PR #19](https://github.com/CosmasMandikonza/Sutryn/pull/19)) | **Z.ai** | Preserved and refined Bob's uncommitted edits, separated `media_status` from `analysis_status`, documented browser codecs (`docs/MEDIA_CODECS.md`), re-encoded `sutryn_sim_A_8s.mp4` from `yuv444p` to `yuv420p`, fixed 390px layout without global `overflow-x: hidden`, pruned intermediate screenshots, and ran live browser QA. |
| **Issue #6 — FFmpeg Preprocessing** | `df391ce` ([PR #20](https://github.com/CosmasMandikonza/Sutryn/pull/20)) | **Z.ai** | Added `ProcessingJob` & `MediaObservation` SQLite tables, FFmpeg frame/audio extraction with exact `source_media_time_ms`, single-producer `FrameFanoutDispatcher` deduplication, no-audio fixture & tests (33/33 pytest). |
| **Issue #7 — FTS5 Search & Adapters** | `9a366d4` ([PR #21](https://github.com/CosmasMandikonza/Sutryn/pull/21)) | **Z.ai** | Implemented case-scoped `LocalSQLiteFTSMemoryEngine`, `VideoDBMemoryEngine`, FFmpeg pixel scene-transition detection, `/api/cases/{id}/memory/*`, and cross-recording citation seek (36/36 pytest). |
| **Issues #13/#14 — Surgical Radiography UI** | `34358e8`, `8a52d65`, `0b006ff` ([PR #22](https://github.com/CosmasMandikonza/Sutryn/pull/22)) | **Z.ai** | Implemented founder-selected Surgical Radiography workspace into `/cases/:caseId`, integrated adapted Cult UI `HaloSegmented`, fixed `HEAD /media` + Vite proxy + playback diagnostics, added DB-persisted recording provenance, verified in Chrome 158 & Edge 158 (38/38 pytest). |
| **Phase 2 — Gemini Multimodal Pipeline** | `f4b5680` ([PR #23](https://github.com/CosmasMandikonza/Sutryn/pull/23)) | **Z.ai** | Integrated official `google-genai` 3.6.1 SDK (JPEG frames + 16 kHz WAV audio + structured JSON uncertainty schema), natural-language FTS5 retrieval, and mocked-SDK contract tests (41/41 pytest). |

---

## 2. Competition Compliance Advisory (Action Required by Founder)

- **Official rule (`aibuilderschallenge-na.bemyapp.com`):** IBM Bob must be the *"required primary development tool"* for building the prototype/proof of concept.
- **Honest risk assessment:** IBM Bob built the entire core Milestone 1 architecture and working full-stack application (`3eadbff` + `0d36c6a`), but subsequent feature milestones (PRs #20–#23) were completed in Z.ai after IBM Bob trial credits expired.
- **Recommended founder actions before submission:**
  1. Disclose both tools truthfully in the BeMyApp entry (highlighting IBM Bob's role in architecting and building the core Case/Upload/FFprobe/Streaming full-stack foundation, and noting Z.ai was used after Bob trial credits were exhausted).
  2. Request written confirmation from the BeMyApp/IBM organizers if needed (or renew/request additional IBM Bob hackathon credits if continuing final polish in Bob).
  3. Never claim Z.ai commits were produced by IBM Bob.
