# ORION source audit — reference patterns for Sutryn

**Source:** user-supplied `orion-mainn.zip`, reviewed 28 November 2026. **Method:** selected Python and frontend sources inspected; no authenticated Gemini/VideoDB/Google Cloud run was executed in this audit. The source archive is *not* a dependency of this repository; keep original reference materials available separately for targeted implementation study.

## 1. What is real and worth studying

| Capability | Exact entry point | Observed source behavior | Sutryn use |
| --- | --- | --- | --- |
| Real-time voice and video | `app/main.py` `/ws/{user_id}/{session_id}` around line 591; ADK `LiveRequestQueue`/runner; `app/static/js/app.js` WebSocket | Browser sends microphone audio/video frames; server forwards to Gemini Live; downstream sends events/tool results to browser | Preserve bidirectional streaming, typed events and visual render-command dispatch |
| Agent orchestration | `app/orion_orchestrator/agent.py` root `LlmAgent`, specialized subagents and root tools | Root chooses between direct tools and specialist routing; callbacks provide an enforcement point | Fewer agents initially, only when independently useful; typed tool authority, case-aware state |
| Searchable video memory | `app/videodb_memory/core.py`, `app/main.py` /api/memory endpoints | SDK upload and index, spoken/visual search, RTStream capture, result retrieval and video compilation | Reuse lifecycle/retry patterns; make indexing per case and citation time-aligned |
| Video lifecycle resilience | `core.py` `_retry_with_backoff`, `_with_timeout`, `wait_for_index` and health/status methods | Attempts to handle provider timeouts/indexing delays and returns errors rather than always throwing | Preserve safeguards; test actual SDK behavior rather than treating source branch as proof |
| 3D anatomy | `app/static/js/anatomy-3d.js` `GLTFLoader`, mesh traversal, fit camera, visibility/rotation | Loads a real GLB, normalizes dimensions, prepares mesh references, exposes rotate/toggle/reset | Make model-driven with typed anatomy assets, premium materials and correct fallback |
| CT navigation | `app/static/js/ct-viewer.js` image-based viewer and landmark navigation | Loads numbered PNG slices and supports scroll/jump | Make series metadata-driven; separate named reference dataset from arbitrary supported studies |
| Command UI | `app/static/js/app.js` `dispatchRenderCommand()` | Calls frontend functions in response to backend tool results | Keep only authorized, typed actions and visible success/failure |

## 2. Where ORION is tailored to one demonstration

- `app/static/js/app.js` approx. lines 17–27 has `CONFIG.videoPaths` with `surgical_video.mp4`, `mmc11.mp4`, and `mmc12.mp4`. A configured demonstration playlist is not a generalized new-case upload workflow.
- `app/orion_orchestrator/tools.py` lines ~46+ defines `_PATIENT_DATA` as a **synthetic** single-patient record; `SURGICAL_PHASES` around ~414 covers VATS left upper lobectomy. This reference configuration is valuable to study but must not become a universal truth.
- `app/static/js/ct-viewer.js` lines ~27–29 explicitly identify landmark calibration to LIDC-IDRI-0001 and a 133-slice series. A new study requires series-specific metadata/landmarks.
- `tools.py` `_SESSION_LOG` around ~573 is module-level in-memory state. ORION `main.py` has a global `InMemorySessionService` and process dictionaries for capture/frame buffers. Generalized multi-case persistence and permission boundaries are not demonstrated by these.
- `tools.py` `capture_surgical_photo()` around ~689 describes saving to a patient chart; inspect actual tool return/UI cache and require real chart persistence before making such a claim.
- Proactive alert logic based on textual scene-description keywords is a brittle signal. It should not stand in for validated surgical observation.

## 3. Important trace: duplicated frame submission

In `app/static/js/app.js` around lines 346–351, a frame is sent as `image_frame` and again as `capture_frame` while capture is active. In `app/main.py` around lines 759–785, **both** message branches call `live_request_queue.send_realtime()` to send image bytes to Gemini; the capture branch additionally pushes to VideoDB. That means Gemini may receive the *same frame twice* in capture mode. A better Sutryn fanout has **one** producer tagged with case/source/time and independently queues frame deliveries to the inference and memory sinks, with bounded backpressure, retries and errors.

## 4. Important trace: auto-ingest and default context

`app/main.py` startup calls `hippocampus.auto_ingest()`; `core.py` around ~1481 reads configured `ORION_VIDEO_URLS` and `ORION_VIDEO_NAMES`. This is useful for seeding a demo, but should not decide which video a user sees. In Sutryn, new case selection and ingest jobs must flow through persistence and case-specific indexes; sample fixtures can be explicitly seeded for exploration but never impersonate real inference.

## 5. What is NOT proven by this source audit

- A real provider integration might fail because of credentials, model changes, quotas or SDK behavior. Source functions alone are not runtime proof.
- No independent accuracy/latency evaluation establishes reliable phase or anatomical recognition across arbitrary procedures.
- A generic GLB model is **not** registered to patient-specific live footage.
- A model's semantic score is relevance, not evidence that a clinical event definitively occurred.
- A single-user tool/demo does not establish clinical safety, patient-chart integration, privacy requirements or multi-tenant reliability.

## 6. What Sutryn must preserve and improve

**Preserve:** live voice and visual interface, tool-driven commands, actual 3D mesh loading, searchable video indexing/retrieval, resilience patterns, source-aware UI.

**Improve:**
1. Real per-case ingest, provider adapters and durable jobs.
2. Explicit media clocks, citation spans and lookup by source_asset_id.
3. Dynamic procedural state with unknown/ambiguous status, no fixed playhead stage table.
4. Versioned procedure profiles and model/assets metadata.
5. Evidence-backed Sentinel checkpoints requiring human confirmation.
6. Durable multi-user and per-case audit trails rather than global singleton state.
7. Tested UI controls, responsive design, actual 3D loading, performance and fallback.
8. Three independent evaluation cases; withhold one from prompt tuning.

## 7. First tests to execute before copying architecture

- Record a frame once and assert each inference provider receives only one payload.
- Upload two different cases; indexing and search must remain case-local.
- Query a retrieved segment and assert the player seeks within an appropriate tolerance of the original timestamp.
- Without video or provider, return a truthful status and no fabricated inference.
- Restart service; case and review state remain available.
- Switch 3D models and missing mesh keys without changing code.

## Source map

```
app/main.py
app/orion_orchestrator/agent.py
app/orion_orchestrator/tools.py
app/videodb_memory/core.py
app/static/js/app.js
app/static/js/anatomy-3d.js
app/static/js/ct-viewer.js
README.md
DEMO_SCRIPT.md
```

**Next action:** SUT-01 calls for the full source/line verified capability matrix plus call graphs. This document is a concise founder-facing audit from the supplied archive, not a substitute for actually executing and verifying the integrations.
