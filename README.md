# SUTRYN

**The operating room's second sight.**

> **Status: planning and issue-driven engineering.** This repository currently documents an intended product; do not interpret product claims as implemented functionality, clinical validation, or a deployed patient-care system.

Sutryn is an emerging surgical intelligence workspace intended to combine:
- **Sight** — procedural context derived from incoming surgical video, paired with an interactive *reference* anatomy experience.
- **Memory** — searchable, source-linked recall of earlier recorded moments.
- **Sentinel** — contextual checkpoints that ask for human confirmation and disclose supporting evidence.

Our first milestone will demonstrate these capabilities using **simulated or appropriately permissioned surgical media**, with truthful unknown states. A single compelling procedure can anchor the demo, but the underlying pipeline must accept new supported clips, cases, and profiles without changing application code or using fixed demo timestamps.


## 2026-11-29 competition release decision

**Do not attempt all 18 issues as sequential blockers.** The project has **two horizons**:

**IBM entry:** a real, newly uploaded supported simulation clip produces time-aligned observations; a source query seeks the actual clip; a usable workspace displays a credible procedural/unknown state, interactive **reference** anatomy, and (if the observed state supports it) a human-reviewed checkpoint. Then a different unseen case must work without code edits. Build the first working slice through [#4](https://github.com/CosmasMandikonza/Sutryn/issues/4) → [#5](https://github.com/CosmasMandikonza/Sutryn/issues/5) → [#6](https://github.com/CosmasMandikonza/Sutryn/issues/6) → [#7](https://github.com/CosmasMandikonza/Sutryn/issues/7) → [#14](https://github.com/CosmasMandikonza/Sutryn/issues/14), with [#12](https://github.com/CosmasMandikonza/Sutryn/issues/12) durable state, [#8](https://github.com/CosmasMandikonza/Sutryn/issues/8) honest phase feasibility, [#9](https://github.com/CosmasMandikonza/Sutryn/issues/9) interactive anatomy, [#10](https://github.com/CosmasMandikonza/Sutryn/issues/10) contextual checkpoint and [#11](https://github.com/CosmasMandikonza/Sutryn/issues/11) voice as progressive integration. [#13](https://github.com/CosmasMandikonza/Sutryn/issues/13) art direction runs **in parallel**, not at the end; [#15](https://github.com/CosmasMandikonza/Sutryn/issues/15) first landing release focuses on a crafted hero, honest product stage and real CTA. [#16](https://github.com/CosmasMandikonza/Sutryn/issues/16) tests begin with the first upload; [#17](https://github.com/CosmasMandikonza/Sutryn/issues/17) contest compliance and submission prep begin immediately.

**Startup horizon:** real operating-room feeds, broader procedure libraries, enterprise roles/EHR integrations, patient-specific registered anatomy, clinical-grade decision support, expanded education/collaboration and monetization. Architect so these remain possible, but don't pretend they are built or block the IBM working slice. Commercial validation is tracked in [#18](https://github.com/CosmasMandikonza/Sutryn/issues/18).

**Unambiguous release proof:** new-case upload, source-derived behavior, timestamp-to-video seek, unknown/failure state, persisted decision where implemented, and actual desktop/mobile browser walkthrough. Never use an exact filename, hardcoded playback moment, or a fixed AI response to drive the production path.

**Visual proof:** Mosaic-inspired editorial hero with Instrument Serif / Inter Tight and warm porcelain/graphite; relevant anatomical 3D model and dark, video-first surgical console. The model is **reference anatomy**, never claimed to be registered to a real patient. The first application must not look like a research paper or a generic card-based dashboard.

**Contest urgency:** the public event page says **December 10, 2026 at 5 PM Eastern**, while its linked official rules still say **December 2, 2026 at 5 PM Eastern**. Get written clarification; plan conservatively for Dec 2. Bob remains the primary coding tool; planning commits here do not satisfy that requirement.

## UI component selection and implementation gates

**New source-backed UI requirement (Nov 30, 2026):** [Component Selection & Screen Blueprint](docs/design/COMPONENT_SELECTION_AND_SCREEN_BLUEPRINT.md) maps **real** Cult UI, React Bits, and Skiper components to Sutryn's screens and describes why the surgical video/timeline/3D anatomy must be custom. The original [Mosaic Creative Brief](docs/design/MOSAIC_CREATIVE_BRIEF.md) defines the storytelling direction but does **not** authorize Bob to improvise generic UI or assume a beige palette is approved. All UI issues #4, #5, #9, #13, #14, #15, #16 now have screen/component-specific acceptance gates.

**Policy:** no UI implementation based solely on "make it premium" or "use these four libraries." Bob must open each selected component's documentation, verify version/free-Pro/CLI/props, adopt/adapt/reject explicitly, then provide actual 1440px/390px browser captures and interaction tests. App UI remains video-first, with real backend state and no research-paper layouts. Awwwards is an inspiration source, not a component registry.

## Start here

**[Engineering roadmap and project entry gate → Issue #1](https://github.com/CosmasMandikonza/Sutryn/issues/1)**

There are **17 numbered workstreams** (SUT-01 through SUT-17), each with a concrete user outcome, file/architecture guidance, failure cases, acceptance criteria and a scoped IBM Bob prompt. They are **open planning issues, not completed features**.

| Gate | Work | Related issues |
| --- | --- | --- |
| 0 — Product contract and development standards | Requirements, ORION audit, real case model, Bob-based setup | [#1](https://github.com/CosmasMandikonza/Sutryn/issues/1), [#2](https://github.com/CosmasMandikonza/Sutryn/issues/2), [#3](https://github.com/CosmasMandikonza/Sutryn/issues/3), [#4](https://github.com/CosmasMandikonza/Sutryn/issues/4) |
| 1 — Real pipeline | Upload, media processing, VideoDB/memory, procedural state, persistence | [#5](https://github.com/CosmasMandikonza/Sutryn/issues/5), [#6](https://github.com/CosmasMandikonza/Sutryn/issues/6), [#7](https://github.com/CosmasMandikonza/Sutryn/issues/7), [#8](https://github.com/CosmasMandikonza/Sutryn/issues/8), [#12](https://github.com/CosmasMandikonza/Sutryn/issues/12) |
| 2 — Immersive experience | Interactive 3D anatomy, Sentinel, voice, design system, case workspace and landing | [#9](https://github.com/CosmasMandikonza/Sutryn/issues/9), [#10](https://github.com/CosmasMandikonza/Sutryn/issues/10), [#11](https://github.com/CosmasMandikonza/Sutryn/issues/11), [#13](https://github.com/CosmasMandikonza/Sutryn/issues/13), [#14](https://github.com/CosmasMandikonza/Sutryn/issues/14), [#15](https://github.com/CosmasMandikonza/Sutryn/issues/15) |
| 3 — Prove it | Unseen-case E2E, performance, IBM submission and startup validation | [#16](https://github.com/CosmasMandikonza/Sutryn/issues/16), [#17](https://github.com/CosmasMandikonza/Sutryn/issues/17), [#18](https://github.com/CosmasMandikonza/Sutryn/issues/18) |

## Hard rules

1. **Real functionality, not a one-video trick.** No scripted `if video === demo.mp4`, fixed timestamps, precomputed "AI" output tables, invented medical observations, or no-op buttons.
2. **Ground every observation.** A model's relevance score is not proof; observations must link to the case and source time.
3. **Be explicit about uncertainty.** Unsupported procedure, invisible anatomy, failed model, missing transcript, and ambiguous phases are real UI states.
4. **Separate medical reference from patient-specific guidance.** A beautiful generic 3D organ model is not registered to a patient's anatomy.
5. **Protect user trust.** Audit review decisions, isolate cases and users, test restarts and failures, keep all demos clearly identified as simulations.
6. **Design beyond templates.** Editorial Mosaic-inspired landing, genuine premium 3D/video, restrained typography and motion; application UI is precise and readable.
7. **One issue → one scoped IBM Bob Plan/Agent workflow → tested implementation → reviewed PR.** No feature is complete because a prompt was sent or a screenshot looks good.

## IBM competition workflow

The North America AI Builders Challenge requires **IBM Bob as the primary development tool** and submission of the required SkillsBuild learning certificate for every teammate. The announced deadline has conflicted between public event page (December 10, 2026) and linked official rules (December 2, 2026); get written clarification and until then plan for **December 2**. [Event](https://aibuilderschallenge-na.bemyapp.com/) · [IBM Bob trial](https://bob.ibm.com/trial)

Implementation of application code is planned for IBM Bob after meeting prerequisites. This README and GitHub issues are planning artifacts prepared in advance, **not evidence that development was performed in Bob**.

## Product and design references

- [Supported video formats and browser codecs](docs/MEDIA_CODECS.md) — browser-verified vs. FFprobe-accepted codecs and FFmpeg transcoding command
- [Founding product thesis in Notion](https://app.notion.com/p/41e011921112817487aecde6d0dd5430)
- [Red-team stress test in Notion](https://app.notion.com/p/42401192111281d2aecfcf473513dba2)
- [Mosaic Intelligence](https://mosaicintelligence.xyz/) — inspiration for editorial medical storytelling (do not copy)
- [ORION reference project](https://cloud.google.com/blog/topics/developers-practitioners/winners-and-highlights-of-the-gemini-live-agent-challenge) — study successful real-time voice, VideoDB and anatomy patterns; implementation reuse subject to permitted rights

**What is implemented today?** On branch `feature/sut-04-05-case-upload-foundation` (PR #19): FastAPI + SQLModel SQLite case/asset CRUD, bounded chunked video upload, FFprobe media validation (`media_status` distinct from future `analysis_status`), HTTP 206 byte-range streaming, and React/Vite routes (`/`, `/cases`, `/cases/new`, `/cases/:caseId`). Local simulation-only development server (no authentication — never upload real patient data). Multimodal AI processing (#6) and VideoDB memory search (#7) are not yet implemented. Original Milestone 1 implementation was built with IBM Bob; final PR #19 corrections and browser verification were completed with Z.ai after IBM Bob trial credits ended.

## Local simulation and deployment

Start the complete application with `docker compose up -d --build --wait`, then open `http://127.0.0.1:8080`. The [deployment guide](docs/deployment.md) covers persistence, verification, recovery and the disabled-by-default VM release workflow.
