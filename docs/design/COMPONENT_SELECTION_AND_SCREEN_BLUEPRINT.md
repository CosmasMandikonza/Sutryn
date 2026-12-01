# Sutryn — Verified UI Component Selection & Screen Blueprint
**Design research:** 2026-11-30. **Status:** researched candidates + proposed integration, NOT installed or visually approved. `docs/design/MOSAIC_CREATIVE_BRIEF.md` remains the narrative reference, but **this file controls component selection and placement.** The previous palette is a candidate, not an approved brand.

## 0. Why the old workflow failed

"Use Cult UI / React Bits / Skiper / Awwwards" is not an implementation plan. It permits coding agents to generate generic cards and decorative effects without ever opening the component pages. We need a **screen → user job → verified component → actual backend data → behavior → failure state → browser proof** mapping.

**Source inspection:**
- **Cult UI** catalog opened and categorized across AI Inputs, App & Workspace, Forms, Feedback & Status, Navigation, Cards, Landing Pages, Media, Effects, Typography: https://www.cult-ui.com/docs/components (redirects to a component; sidebar exposes catalog). Inspected Halo Dropzone, Halo Segmented, Feature Sticky Section, Hover Video Player, Cutout Card, Halo Toast, Halo Badge, Direction Aware Tabs; listed Side Panel but that detail page could not be fully fetched.
- **React Bits** full catalog opened: https://www.reactbits.dev/get-started/index (visible list of text, animation, navigation, 3D, media effects). Inspected Split Text, Animated Content, Scroll Reveal, Model Viewer, Animated List, Target Cursor. Actual source installation and framework integration still need to be run in Bob.
- **Skiper UI** component index page was JS-loading in the web text fetch; individual catalog pages and its enumerated component list are available at https://skiper-ui.com/v1/preview/skiper24 and https://www.skiper-ui.com/docs/quick-start . Inspected #36 Interactive3d Hero, #67 Video Player 001, #58 Text Roll Navigation, #41 Progressive Blur, and free/pro access. Some named candidates are paid.
- **Awwwards** https://www.awwwards.com/ and https://www.awwwards.com/websites/webgl/ : **benchmark and inspiration library, not a component registry**. Relevant filters: WebGL, 3D, Storytelling, Interaction Design, Responsive, Typography, UI Design. Judge transferable interaction/layout mechanics—not a blanket "Awwwards-level" prompt.
- **Mosaic** https://mosaicintelligence.xyz/ remains the narrative/interactive medical reference, not a source of copied assets or locked beige palette.

### Status vocabulary
- **P0 integrate/adapt** = worth trying in the early real UI; must verify source/deps/function before adoption.
- **P1 evaluate** = may contribute after real app works; choose only if it improves actual usability/brand.
- **Reject for stated purpose** = naming or mechanics are wrong for Sutryn.
- **Custom core** = no showcase component substitutes for real case/timeline/anatomy engineering.

## 1. Concrete selection matrix: verified components, exact placements

| Sutryn screen/location | Component or implementation | Source (exact) | Priority | Intended behavior and data connection | Rejection / adaptation caveat |
| --- | --- | --- | --- | --- | --- |
| **Marketing header** `/` | Skiper **Text Roll Navigation #58** | https://skiper-ui.com/v1/skiper58 | P1 | Hover/focus rolls the wordmark/nav label; links route to real story chapters, product and contact; static on reduced motion | Use only on marketing nav, not clinical workspace. Free component; confirm attribution requirements. |
| **Hero headline** `/` | React Bits **Split Text** | https://www.reactbits.dev/text-animations/split-text | P1 | One entrance reveal for "The operating room's second sight"; SEO/static content exists without JS; reduced motion disables | Never apply to clinical labels, captions or long paragraphs. |
| **Hero 3D anatomical center** `/` | **CUSTOM** Three.js/GLTF anatomical stage, studying ORION `anatomy-3d.js`; optional React Bits **Model Viewer** as behavior reference | https://www.reactbits.dev/components/model-viewer | P0 custom | Real relevant GLB, orbit/rotate, structure select/highlight, reset, aria alternatives, image poster on failed WebGL; correct source/rights and *reference anatomy* label | React Bits Model Viewer is a **product-style** viewer, not confirmed to provide anatomical hierarchy, correct structure mapping or patient registration. Do not install a 3D gimmick as the clinical viewer. |
| **Problem narrative** `/#problem` | React Bits **Scroll Reveal** *or* **Animated Content** | https://www.reactbits.dev/text-animations/scroll-reveal ; https://www.reactbits.dev/animations/animated-content | P1 choose one | A short evidence/timeline story is revealed in 2–3 beats, only once; scroll never blocks content | No words flying everywhere; motion supplementary. |
| **Sight / Memory / Sentinel chapters** `/#technology` | Cult UI **Feature Sticky Section** | https://www.cult-ui.com/docs/components/feature-sticky-section | **P0 design** | Three accessible click/scroll triggers switch one shared media stage. Sight shows relevant visual/anatomy reference, Memory reveals original footage timestamp, Sentinel shows reviewable checkpoint. All illustrative vs live states labeled | Must adapt the example's generic text panels into real Sutryn visual content. Never produce 3 disconnected feature cards. |
| **Marketing video teaser** `/#product` | Cult UI **Hover Video Player** | https://www.cult-ui.com/docs/components/hover-video-player | P1 | On hover/tap previews a permissioned simulation clip with thumbnail, lazy loading, mute and controls. Click opens actual full product theatre | Appropriate for teaser/gallery ONLY; do not use as the case editor/player with precise timestamped citations. |
| **Optional full-screen demo video popup** `/` | Skiper **Video player 001 #67** | https://skiper-ui.com/v1/skiper67 | P1 alternate | Real narrated recording in a modal, using media-chrome controls | Avoid installing both this and Cult Hover Video Player unless they serve genuinely distinct flows. Not the main surgical console. Free component; attribution on free tier. |
| **Create case / upload** `/cases/new`, `/cases/:id` | Cult UI **Halo Dropzone** | https://www.cult-ui.com/docs/components/halo-dropzone | **P0 integrate** | Select and drag video/audio, type/size validation, real backend upload endpoint, per-file progress, keyboard browse, retry and error | Docs examples emphasize images/docs. Explicitly adapt `accept` and tests to real supported MP4/WebM/audio; the component alone does NOT implement the backend. |
| **Case library featured media preview** `/cases` | Cult UI **Cutout Card** (optional one **featured** case only) | https://www.cult-ui.com/docs/components/cutout-card | P1 | Video/poster, nonfabricated case title, status, route to actual case detail. Hover reveals action; keyboard always reaches it | Docs use Next.js `next/image`; **Vite adaptation required**, and don't turn every case into an oversized tile. A structured list/table remains primary. |
| **Case library rows & memory results** `/cases`, `/cases/:id` | **Custom list/virtualized rows**; React Bits **Animated List** as selection-motion study | https://www.reactbits.dev/components/animated-list | P0 custom/P1 motion | Actual fetched cases and source results, selection focus, keyboard arrows, loading and empty states, long list virtualization | Do not apply spring-motion to every update of a large event stream; content first. |
| **Workspace mode switches** `/cases/:id` | Cult UI **Halo Segmented** | https://www.cult-ui.com/docs/components/halo-segmented | **P0** | Switch Evidence / Transcript / Anatomy or Recorded / Live only when those modes really exist; controlled selection, accessible labels | Mode switch cannot change underlying case; no phantom live mode. Base UI and Motion dependencies to verify. |
| **Workspace video player** `/cases/:id` | **CUSTOM source-timed player** with actual HTMLVideoElement, range requests and precise seek | Native web media + optional media-chrome for controls | **P0 custom** | Play/pause, playbackRate, seek, currentTime, audio/captions, sync selected event and transcript with backend source offsets; actual media stream | **DO NOT** use Skiper Video Player 001 or Cult Hover Video Player as this core; modal/hover mechanics break timeline/evidence integration. |
| **Procedural timeline** `/cases/:id` | **CUSTOM typed timeline** (canvas/SVG/DOM with virtualization as needed) | Application source data (not a library demo) | **P0 custom** | Renders observations as `case_id/source_id/start_ms/end_ms`; selecting item seeks media and highlights evidence; scrub historical phase state | A generic card carousel/timeline calendar is not correct temporal evidence. |
| **Evidence inspector** `/cases/:id` | **CUSTOM persistent resizable right panel**, accessible mobile drawer (Radix/shadcn Sheet pattern); Cult UI Side Panel as optional reference | https://www.cult-ui.com/docs/components/side-panel | **P0 custom** | Compare source spans, show original provenance/uncertainty, review decision and API mutation. Mobile: bottom/right drawer with focus management | Side Panel listed in directory but detailed page was inaccessible in this inspection; do not pretend API verified or install blindly. |
| **Processing/error feedback** case/workspace | Cult UI **Halo Toast** + **Halo Badge** selectively | https://www.cult-ui.com/docs/components/halo-toast ; https://www.cult-ui.com/docs/components/halo-badge | **P0** | Real server-driven upload failure/retry and save status; phase unknown and actual connected status. Toast only for short operation feedback | Pulsing 'LIVE' cannot appear while replaying an offline video; don't decorate clinical safety alarms. |
| **Evidence view tabs** workspace optional | Cult UI **Direction Aware Tabs** | https://www.cult-ui.com/docs/components/direction-aware-tabs | P1 | Animated switching between modest-height evidence details if segmented control is insufficient | Avoid tabs that animate very large video canvases or steal keyboard focus. |
| **Reviewer disposition actions** `/cases/:id` | **Plain accessible button/choice + confirmation details**, Halo Toast on persist | Native/Radix/shadcn primitives | **P0 custom** | Confirm / dismiss / unresolved changes stored through server API with author, timestamp, evidence; blocked/failed shows error | Never use exciting sliding/fuse buttons to imply clinical confirmation or safety. |
| **Tiny controls/tooltip polish** marketing or app | Skiper **Progressive Blur #41** (optional); **Vercel Tooltip #43** only if verified | https://skiper-ui.com/v1/skiper41 ; https://skiper-ui.com/v1/skiper43 | P1 | Helps readability over media and information-dense controls | Apply sparingly, ensure text remains visible/contrast compliant. Free vs Pro status must be verified per page. |

## 2. Specific component traps we identified

**Do not install based on name alone:**
- **Skiper Interactive3d Hero #36** (https://skiper-ui.com/v1/skiper36) is a **Three.js voxel painter** with cube placement/removal. It is **not an anatomical model viewer**. It is a Pro component; reject for Sutryn's hero/anatomy viewer.
- **Skiper Video Player #67** (https://skiper-ui.com/v1/skiper67) is a **hover thumbnail opening a fullscreen modal** using media-chrome. Useful for landing promotion, **not** the integrated scientific evidence workspace.
- **React Bits Model Viewer** (https://www.reactbits.dev/components/model-viewer) is described as a product-style 3D model viewer. It is a reference/prototype candidate, **not a proven medical anatomy engine**.
- **Cult UI Cutout Card** shows `next/image` usage, so an unmodified Next-specific variant may not integrate into our proposed React/Vite app.
- **Halo Dropzone** gives a styled input, not upload persistence. Its data/API wiring is part of Sutryn #5.
- **Awwwards** is a design reference gallery, not an npm dependency. Don't tell Bob to install “Awwwards components.”
- **All large mouse-following, floating neon, glitch text, perpetual gradients, particle fields, 3D perspective cards and fake chart widgets**: reject as default UI. They compete with surgical footage and make important labels less trustworthy.

## 3. Actual screen composition blueprint (not generic "premium" guidance)

### Landing `/` — seven chapters, prioritize a working first three
| Region | Layout / hierarchy | Components |
| --- | --- | --- |
| Header | slim full-width, wordmark left, 3–4 honest links center/right, one prototype CTA; mobile accessible menu | Custom semantic nav; Skiper #58 *optional* desktop hover only |
| Hero | asymmetrical full-bleed stage, 1 large headline + 1 concise line; **60%+ visual footprint** for relevant 3D model on desktop; full-width model then text on narrow mobile | Custom GLTF stage; React Bits Split Text *one time only* |
| Problem | three scroll chapters telling the gap between observed moments and recollection | React Bits Scroll Reveal OR Animated Content once |
| Product theatre | 16:9 large actual product video/preview, clear "simulation" label, CTA leads to working case route | Native video / Cult Hover Video Player for teaser |
| Capability chapters | shared sticky canvas with Sight, Memory, Sentinel triggers, one visual updates in place | **Cult Feature Sticky Section** adapted |
| Evidence credibility | one clickable source time opens original clip, compare observations to evidence | Reused real product component if backend available |
| Final CTA | large statement, one working action, concise footer | Custom; optionally Skiper #58 nav motion |

**Visual rule:** choose palette after comparing 3 rendered directions (radiography blue-black vs obsidian clinical-white vs Mosaic porcelain). Typography has to support the anatomy; color is not identity by itself.

### Case library `/cases`
- Top: page title, short descriptive line, **Create Case** primary CTA, search/filter if there are real cases.
- Main: real **case rows** with source poster, name, procedure profile, asset count, duration/processing state. Optional **one** featured Cult Cutout Card; not 12 identical rounded cards.
- Empty: engaging medical stage still/poster + "Create your first case" + supported upload types. No fabricated "4,382 analyzed cases" stats.
- Selected case routes to a genuine `/cases/:id`; filters driven by actual data.

### Create case `/cases/new`
- Compact 2-step guided flow, not a full-screen generic wizard:
  1. Case name and (optional supported) procedure profile.
  2. **Halo Dropzone** wired to file validation, real upload, progress, retry, server errors.
- Upload complete routes to the newly created case. Show `queued/processing/ready/failed` based on server state; do not invent AI progress percentages.

### Case workspace `/cases/:id` — 1440px intended composition
- **50–80px** compact left case/navigation rail (or collapsible).
- **60–68%** central working region: wide playable video; aligned precision timeline directly below; transcript/source search immediately reachable.
- **28–34%** right evidence inspector, persistent on desktop; resizable only if justified; never three competing large cards.
- **3D reference** toggled as deliberate split view with video, or model-only; do not force both into tiny tiles. Phase-focus selection comes from supported observed state or explicit user control, never video filename.
- **Top strip**: current case and source, simulation status, processing state, one selected procedure context; no decorative KPI chips.
- **Bottom timeline**: source-time event spans; scrubbing/seek refreshes selected event, transcript segment, and historical state; unknown is valid.
- **Mobile (390px)**: video at full width, compact timeline, tabs for Evidence/Anatomy/Transcript and accessible drawer; no miniaturized 3-column desktop.
- User task: Upload → process → inspect observation → seek evidence → focus reference anatomy → confirm/mark unknown checkpoint → refresh/persist.

### Optional voice UI
Voice is a *tool interface*, not a giant chatbot. Small listen state + transcript caption and a command result; keyboard button equivalents. Avoid AI Input templates that turn surgical workspace into a conversational SaaS home page.

## 4. Installation and integration must be deliberate

1. **FIRST** Bob reads each selected source page and opens interactive preview/source when accessible. Record component version, exact registry command, dependencies, prop/API limits, accessibility caveats, source/asset/license terms, and whether component is free/Pro.
2. Cult UI's current shadcn registry supports React/Vite + Tailwind; docs example: `pnpm dlx shadcn@latest add @cult-ui/halo-dropzone` (https://www.cult-ui.com/docs/installation).
3. React Bits supports TypeScript/Tailwind variants; exact docs command for Split Text: `npx shadcn@latest add @react-bits/SplitText-TS-TW`; inspect implementation and bundle size before adopting.
4. Skiper free component example: `pnpm dlx shadcn add @skiper-ui/skiper58` (https://skiper-ui.com/v1/skiper58). Skiper's quick-start says some components are Pro and the **free tier requires attribution**; verify on each source page. Do not blindly install Pro dependencies or publish credentials.
5. Use only 1–2 animation libraries and avoid installing entire catalog packages. Reconcile `motion` / `framer-motion` APIs and duplicate animation dependencies deliberately. Keep actual library source under version control and adapt locally.
6. **Every imported control must bind to real Sutryn state or a clearly labeled design preview**. If unavailable, explicitly disabled/empty; no console-only fake actions.
7. Never insert component-library demo images, random characters, default AI starter inputs, canned stats, or unlicensed medical patient assets into production app.

## 5. Every UI PR requires a **component decision record** (in PR body)

| Required field | What reviewer should see |
| --- | --- |
| Region/route | Exact screen and viewport, e.g. `/cases/:id` evidence inspector |
| User job | Why the element matters; what interaction finishes |
| Source + exact example | Component name + direct URL + reviewed source version |
| Adopt/adapt/reject | Why this is the right mechanical fit vs native/custom alternative |
| Data contract | Which case/asset/evidence/status fields drive it |
| Loading / empty / error / unknown | Screenshots and interactions for each relevant state |
| Keyboard/mobile/reduced motion | Tests at 1440/390/320; pointer-only not accepted |
| Browser evidence | Real screenshot AND interactive test or short browser recording |
| Scope and performance | Bundle/performance implications and fallback |
| Truthfulness | Demo data explicitly marked, no unsupported clinical conclusions |

### Mandatory screenshot-based visual review
- Before coding: 2 **different** real browser-rendered compositions (desktop 1440 and mobile 390), evaluated against reference mechanics; no generic generated cards.
- After coding: compare to approved composition. Run actual Playwright/browser smoke: nav works; upload works; modal focus; timeline seek; model rotates/fallback; breakpoint fit; errors visible; reduced motion honored.
- Inspect visual hierarchy: first viewport should communicate surgical intelligence in **under five seconds**. If 3 equal cards, a data table, and a chatbot dominate the hero, **reject** the design.
- Clinical interface: video must remain legible and more visually prominent than surrounding text. All evidence results source-backed.
- Stop using abstract quality claims. Require the screenshots, source references and successful interaction proof.

## 6. IBM Bob work sequence (follow after required competition setup)

**Design pass (in parallel to real backend):**
- **A. Read this document, its linked component pages and issue #13.** Produce a short approval table of selected/rejected components with screenshots of 2 landing and 2 workspace compositions at 1440+390; founder chooses.
- **B. Integrate 3 high-ROI components first**, each tied to its route: Cult Halo Dropzone into working `/cases/new`; Cult Halo Segmented into workspace; Cult Feature Sticky Section into landing chapter storyboard. Test import/runtime/deps and mobile.
- **C. Custom craft core:** medical 3D stage (reuse ORION's real GLTF patterns), source-timed HTML video player, evidence timeline/inspector; wire each to real backend contracts.
- **D. Add only restrained extras** (Split Text once; Skiper Text Roll on marketing links; Hover Video Player for teaser) after baseline looks excellent and the interaction serves a purpose.

**Do not** ask Bob "browse these four links and make the UI nice." Ask it to implement a specified route, component, data contract and acceptance test. Do not tell it to do all 20 components in one generation.

## 7. Suggested issue acceptance additions
- **#13 Visual Design:** create and maintain this mapping, verify exact source pages, choose palette/typography and render 2 composition options at mobile/desktop; founder review *before* heavy JSX.
- **#15 Landing:** implement Custom Anatomy Stage + one-time Split Text + Feature Sticky Section story; use video teaser only where needed; preserve real CTA and source states.
- **#14 Workspace:** implement source-timed player, timeline, responsive inspector, and Halo Segmented UI backed by real case; no magic video modal.
- **#5 Case Upload:** use Halo Dropzone but test MP4/WebM and backend validation/persistence.
- **#9 3D:** do **not** use Skiper Interactive3d Hero voxel painter as anatomical content; build/adapt actual GLTF model renderer and source mapping; distinguish reference from registered anatomy.

**Status note:** This research verified documentation/catalog descriptions and selected component detail pages. It is **not** a rendered hands-on preview of every component, does **not** mean all library variants were source-reviewed, and does **not** prove the integrations run in Sutryn. That verification belongs to the listed Bob/PR gates.
