# SUTRYN — Official Project Description (IBM AI Builders Challenge)

**Tagline:** *The operating room's second sight.*  
**Repository:** https://github.com/CosmasMandikonza/Sutryn  
**Category:** AI for Good / Healthcare Education & Surgical Intelligence  
**Status Disclosure:** Local simulation and educational prototype — **not** cleared for clinical care, diagnosis, or real patient data.

---

## 1. The Problem

Surgery unfolds across hours of continuous visual and spoken context, yet understanding disappears as soon as a moment passes. Surgical trainees—especially at smaller community hospitals, rural teaching programs, and under-resourced medical institutions—rarely have access to expensive proprietary operating-room capture consoles or dedicated video-review analysts. Reviewing long simulation recordings to inspect a critical instrument approach, recall an earlier verbal checkpoint, or compare cases requires tedious manual scrubbing with no source-linked evidence trail.

## 2. Our Solution: Sutryn

Sutryn is a video-first surgical intelligence workspace built around three connected pillars grounded in original source timestamps:

1. **Sight (Real Media Ingestion & Multimodal Observation):** Ingests arbitrary uploaded surgical simulation recordings, validates container/stream integrity with FFprobe, extracts deterministic source-timed keyframes and 16 kHz mono audio via FFmpeg, detects visual scene transitions, and integrates with Google Gemini (`google-genai` SDK) to generate source-grounded visual and spoken observations with explicit uncertainty notes.
2. **Memory (Case-Scoped Evidence Retrieval & Click-to-Seek):** Indexes genuine persisted observations per isolated surgical case (using SQLite FTS5 locally, with a provider-neutral VideoDB adapter when configured). Reviewers ask natural-language questions, inspect provenance-labeled citations (`Relevance ≠ clinical truth`), and click any citation to jump the HTML5 `<video>` player directly to the exact millisecond in the original recording—even across multiple recordings in the same case.
3. **Sentinel (Planned Progressive Extension):** Contextual human-reviewed checkpoints tied directly to source timestamps rather than autonomous clinical claims (tracked in Issue #10).

## 3. Target AI for Good Beneficiaries & Impact Hypothesis

- **Primary beneficiary:** Surgical residents, fellows, and clinical educators at smaller or resource-constrained training programs who practice on box trainers, phantoms, and permissioned educational recordings using ordinary laptop hardware.
- **Testable impact hypothesis:** By running deterministic preprocessing, local FTS5 search, and browser-based byte-range review on standard hardware—without proprietary OR towers—trainees can locate and review critical simulation moments in seconds rather than scrubbing linearly through long recordings.
- **Clinical honesty boundary:** Sutryn makes **no** claims of measured patient outcomes, clinical clearance, or autonomous diagnostic accuracy. Missing credentials, unindexed cases, missing audio tracks, and uncertain frames are surfaced as explicit, truthful product states.

## 4. Technical Architecture & Innovation

- **Backend:** Python FastAPI + SQLModel SQLite (case-isolated relational tables + SQLite FTS5 `porter unicode61` virtual index), bounded 8 MiB chunked uploads with 413/cleanup enforcement, FFprobe media validation, FFmpeg frame/audio/scene-transition extraction, HTTP 206 byte-range + `HEAD` streaming, single-producer `FrameFanoutDispatcher` (preventing duplicate frame submission), official `google-genai` SDK adapter, and per-case isolated `VideoDBMemoryEngine` adapter.
- **Frontend:** React 19 + TypeScript + Vite + Tailwind CSS v4 in an authored **Surgical Radiography** dark optical console (`#071015` / `#0B171F` / `#47AFC1`), integrating real **Cult UI `HaloSegmented`** (`@base-ui/react` + `motion` with `useReducedMotion`), a purpose-built precision source-millisecond timeline with clickable visual-shift markers, keyboard scrubbing, expandable technical diagnostics, and responsive desktop (`1440px`) + mobile (`390px`/`320px`) layouts.
- **Zero hardcoded demos:** No filename-keyed logic, no canned timestamps, and no fabricated clinical findings. Every observation, provenance record, and search citation is persisted in SQLite and scoped strictly to `case_id`.

## 5. Honest Tool Provenance (IBM Bob + Z.ai)

- **IBM Bob** built the foundational Milestone 1 vertical slice (FastAPI/SQLModel backend, chunked upload pipeline, FFprobe validation, HTTP 206 streaming, React/Vite routes, initial test suite, and initial PR #19 fixes — commits `3eadbff`, `0d36c6a`, and recovered uncommitted edits) until IBM Bob trial credits expired.
- **Z.ai** recovered IBM Bob's partial edits and completed PR #19 verification, FFmpeg preprocessing & fanout (PR #20), SQLite FTS5 & VideoDB/Gemini retrieval (PR #21, PR #23), and the founder-approved Surgical Radiography workspace redesign (PR #22).

## 6. Current Limitations & Next Roadmap

- **Live AI keys:** `GEMINI_API_KEY` and `VIDEODB_API_KEY` are currently unset in local development; adding `GEMINI_API_KEY` activates live `google-genai` observations immediately without code changes.
- **Security boundary:** Local simulation-only development server (no authentication/RBAC yet); must not be deployed publicly with sensitive or patient data.
- **Next milestones:** Case Library (`/cases`) and Landing Page (`/`) visual upgrades, live Gemini/VideoDB integration testing with credentials, Procedural State Engine (Issue #8), interactive reference 3D anatomy (Issue #9), and human-reviewed Sentinel checkpoints (Issue #10).

---

## Verification Status (updated 2026-12-08)

Capabilities described in this document are limited to what has been
**demonstrated and recorded** in the repository:

- Deterministic FFmpeg visual-shift/audio analysis with exact source
  timestamps; case-scoped FTS5 retrieval with verified no-match behavior.
- Explicit evidence provenance on every observation: `live_model`,
  `deterministic`, `human`, `qa_fixture`, `unverified`. AI citations count
  ONLY provably live-model output; QA fixtures are visibly badged and
  never counted.
- Verified tool execution: every seek/playback/capture/anatomy action is
  acknowledged only after the ACTUAL application state confirms it
  (durable case-bound request ledger).
- Gemini Live voice adapter implemented and contract-tested; live voice
  and live-model inference require a configured GEMINI_API_KEY and are
  explicitly NOT yet demonstrated (see docs/evaluation/ws-f-results.md).
- Primary demonstration case: "Laparoscopic Trainer — Synthetic Fixture"
  — footage generated by this project itself (fully rights-cleared).
  Reference anatomy is labeled as generic and NOT procedure-matched.
