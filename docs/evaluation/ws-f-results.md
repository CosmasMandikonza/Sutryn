# WS-F Evaluation — recorded results (2026-12-07)

**Truthfulness statement.** This document records what the implemented system
actually did during verification on 2026-12-07. No result below is simulated
in prose: every observation was produced by the running backend, and every
provider interaction used an injected test double because **GEMINI_API_KEY is
not configured in this environment**. Live-model evaluation (latency, cost,
genuine inference quality on held-out recordings) remains an EXTERNAL GATE
until the founder configures a key. Nothing here should be read as evidence
of live Gemini behavior.

Environment: local simulation-only server, backend on 127.0.0.1:8000, Vite
dev server on :5173, SQLite dev DB, FFmpeg 9.1 (WinGet build), Python 3.14.

## 1. Provenance isolation (Priority 1) — VERIFIED

| Check | Recorded result |
|---|---|
| Temporal run via injected double | All persisted observations carry `evidence_kind=qa_fixture`, `provider=gemini` (adapter name), honest uncertainty note |
| AI citation count | Header shows "Media verified · AI offline" — QA fixtures contribute **0** AI citations (previously falsely counted 3) |
| Memory status | `ai_observations_count=0`, `qa_fixture_count=3`, `deterministic_events_count=6` on the QA case |
| Search hits | Hits are returned but marked `evidence_kind=qa_fixture`, `model_generated=false` |
| Context endpoint | `evidence_kinds=["qa_fixture"]`, `qa_fixture_support=true`; UI shows "QA FIXTURE — not AI evidence" chip |
| Checkpoint generation | Generates **nothing** from fixture-only evidence (regression-tested) |
| Report draft | `qa_fixture_present=true`; every finding carries provider/model/uncertainty/observation id |
| Clean case | Fresh case + frames job: `qa_fixture_count=0`, deterministic events classified — no cross-contamination |
| Quarantine | Pending checkpoints whose evidence is entirely QA fixtures are flagged `quarantined_qa`; source captures untouched (regression-tested) |
| Seed script | Refuses to run without explicit `--case-id/--asset-id/--confirm-qa-fixture`, refuses when GEMINI_API_KEY is set |

## 2. Tool execution and verified ACKs (Priority 2) — VERIFIED (typed path)

Recorded in-browser (1440px) against the real backend:

| Command | Server status | Verified application |
|---|---|---|
| `seek 3` | `seek_source ok` | Player seeked; context re-fetched at 0:03.0; ACK compares real `seeked` event time |
| `capture` + Confirm | `capture_source_frame ok` | Nothing persisted until explicit confirm; persisted record identity equals the FROZEN request asset/timestamp; file unique per capture |
| `play` then `pause` | `set_playback ok` ×2 | Video genuinely played (3.0s → 13.9s) and the tool pause genuinely stopped it; autoplay rejection would surface as failed |
| `search micro-robot workspace` | `search_evidence ok` | 3 citations rendered with provenance; citation click seeks |
| `anatomy` | `open_reference_anatomy ok` | Anatomy tab actually activated |
| replayed `request_id` | `409 REPLAYED_REQUEST_ID` | Durable ledger survives restarts (DB rows) |
| ACK double / cross-case | `409` / `404` | Ledger is case-bound; outcome recorded once |

Voice adapter (contract §5): implemented and contract-tested with an injected
fake — offline honesty (`offline_unconfigured` + typed path remains usable),
tool calls gated on browser ACK, `send_tool_response` carries the ACTUAL
outcome, ACK timeout reports failure to the model. **Real microphone utterance
is NOT yet verified** — it requires a configured key (external gate). Push-
to-talk mic path (AudioWorklet 16 kHz mono PCM, ScriptProcessor fallback,
mic-denied handling) is implemented client-side.

## 3. Retrieval accuracy & timestamps (Priority 5) — PARTIAL

- Lexical FTS5 retrieval verified: exact-span hits (8000–10000 ms etc.) with
  correct source timestamps (existing regression suite).
- Semantic ranker: implemented but inactive without a key.
- **Held-out recording inference: NOT PERFORMED** — requires live provider.
  The protocol below is ready to run once credentials exist.

## 4. Unsupported-input behavior — VERIFIED (recorded from real runs)

| Input | Recorded behavior |
|---|---|
| Malformed provider JSON | Window marked failed; raw text never persisted (temporal suite) |
| No GEMINI_API_KEY | Temporal windows report honest failure; `ai_observations_count=0`; UI "AI offline" |
| Unknown tool name | `400 UNKNOWN_TOOL` |
| at_ms beyond duration | `422 AT_MS_OUT_OF_RANGE` |
| Focus on non-existent structure | ACK fails: "not present in the loaded anatomy geometry" |
| Mic denied | Honest "Microphone access denied — voice input unavailable" + typed path intact |
| Replay of request id | `409 REPLAYED_REQUEST_ID` (durable) |

## 5. Processing time / provider cost

- Deterministic pipeline (frames mode, 12 s clip): runs within the pytest
  suite in seconds (see CI-local runs).
- Live-provider latency/cost: **unavailable without credentials** — fields
  intentionally left blank rather than estimated.

## 6. Live-evaluation protocol (ready to execute when credentials are configured)

1. Configure `GEMINI_API_KEY` (server-side only; never client-side).
2. Ingest ONE rights-cleared held-out simulation recording not used in any
   prompt or test fixture; record its SHA-256.
3. Run temporal analysis; export the report revision JSON + Markdown.
4. Record per-window: latency, request/token counts from provider billing,
   observation counts, rejected-window counts, exact source timestamps.
5. Voice: verify one real microphone utterance end-to-end (tool call →
   verified ACK → spoken response), record round-trip latency.
6. Attach results to this file with the date and provider model versions.

## 7. Known defects / honest limitations at this checkpoint

- Live-model inference, voice round-trip and provider cost/latency remain
  UNVERIFIED until credentials are configured (external gate).
- Royal Society clip rights review pending (source attribution shown in-UI);
  BodyParts3D license review tracked separately.
- In the Vite dev server, React StrictMode double-mount previously stacked a
  stale (black) canvas over the live anatomy renderer; fixed by removing
  stale canvases at mount (verified rendering of real trachea/bronchus
  geometry, `docs/qa/2026-12-07/04-anatomy-geometry.png`).

## Attribution

Development used AI-assisted coding tools — **IBM Bob** (during its trial
period, founder-reported) and **Z.ai** models thereafter. Repository
history verifies WHICH work happened when, but cannot attribute which tool
produced each commit; the per-milestone tool role recorded in
`docs/submission/IBM_BOB_EVIDENCE.md` is founder-reported, and the
challenge's primary-tool eligibility question remains open with the
organizers (SUBMISSION_CHECKLIST item 6).


## 8. Demonstration-footage provenance & intake requirements (added 2026-12-08)

### Current synthetic fixture (infrastructure testing ONLY — never presented as surgical evidence)

- Generator: `backend/scripts/generate_test_videos.py` (project-authored FFmpeg drawtext/scenes; inputs are synthetic slates generated on this machine — no third-party material).
- Clip: `test_data/sutryn_sim_procedure_laparoscopic_12s.mp4` (12.0 s, 1280x720, H.264 + AAC; scene cuts at 4.0 s / 8.0 s).
- SHA-256: `3204917495d2a1b7ed62b7af3bb35d1ce96ab4cd5d658235485a67b100183aa2`
- Demo case: "Laparoscopic Trainer — Synthetic Fixture (self-generated, rights-cleared)" (`ecc5a6b9-259e-44d6-82d0-a0341b671562`).
- Explicit limits (per review at 0f913bf): it is an object-manipulation fixture, NOT a real surgical procedure, and does not demonstrate procedural comprehension. Reference anatomy stays unrelated and labeled as such.

### Held-out recording intake checklist (HUMAN REQUIRED before live validation)

1. **Footage**: team-recorded nonpatient physical-trainer task OR dataset with explicit cloud-processing and public-demo permissions (document the license/consent text and link).
2. **Identity**: recording filename, duration, resolution, recording date, equipment context; SHA-256 recorded here after upload.
3. **Independent annotations**: timestamped activity intervals written by a human reviewer BEFORE model inference (stored alongside, never generated by the model being evaluated).
4. **Coherence check**: instruments, observable actions, retrieval queries and educator review must all make sense for the SAME activity.
5. Only then run the live protocol in section 6; record model versions, latency, cost, coverage, limitations, and the honest no-match behavior.
