# SUTRYN — Mosaic-inspired creative direction (founder review brief)

**Status: creative specification, not a finished implemented design.** Reviewed reference: https://mosaicintelligence.xyz/ . Additional references: https://heypcb.ai/ , https://www.cult-ui.com/docs , https://reactbits.dev/ , https://skiper-ui.com/ . Workstream: [SUT-12](https://github.com/CosmasMandikonza/Sutryn/issues/13) + [SUT-14](https://github.com/CosmasMandikonza/Sutryn/issues/15).

## Implementation precedence — verified component catalog

**November 30, 2026:** [Component Selection & Screen Blueprint](./COMPONENT_SELECTION_AND_SCREEN_BLUEPRINT.md) is the source-backed catalog-to-screen map. It supersedes generic instructions to use named design libraries and clarifies which items are suitable for landing, upload, timeline, status, 3D and inspector. Warm porcelain is only one palette **candidate**, not a locked brand choice. Design must be reviewed through actual desktop/mobile compositions and source-specific integration checks.

## Visual north star

**Sutryn — The operating room's second sight.**

Surgical industrial design meets scientific editorial. The page should communicate important new technology, not read like a research paper, and not resemble a common SaaS template. Mosaic's core mechanic is a narrative sequence built around an interactive medical subject. Sutryn should adapt the *experience principle*, not copy Mosaic's proprietary graphics, wording or code.

The site must show the product doing something. Functional capabilities derive from the current Sutryn backend or are clearly marked simulation/preview. Do not invent diagnosis, nerve visualization, clinical safety alerts, surgeons, client testimonials, certifications, metrics or FDA approval.

## Typography, colors, layout (proposed Sutryn implementation, not audited Mosaic CSS)

| Token | Value | Purpose |
| --- | --- | --- |
| Canvas | `#F1EFEC` | warm editorial background |
| Paper | `#FFFFFF` | secondary light material |
| Ink | `#1B1B1B` | principal text |
| Supporting ink | `#4B4B4B` | secondary copy |
| Muted | `#8C8C8C` | captions, subject to contrast audit |
| Divider | `#DAD7D2` | fine structural rules |
| Stage | `#151718` | immersive product theater |
| Light ink | `#F1EFEC` | dark-stage text |
| Sutryn accent | `#668E9B` | restrained selected/active states |
| Display type | **Instrument Serif** | large editorial titles, occasional italic contrast |
| UI/body type | **Inter Tight** | all nav, controls, product data labels |
| Technical type | `ui-monospace` | timestamps, state/coordinates, measurements |
| Max editorial content width | ~1360px | large visual stages |
| Side gutter | `clamp(20px, 5vw, 88px)` | desktop → mobile |
| Hero headline | `clamp(64px, 8vw, 132px)` | generous editorial rhythm |
| Mobile hero | `clamp(49px, 11vw, 78px)` | keep typography intentional |
| Body | 17–19px desktop, 16px mobile | legible prose |
| Control movement | ~180ms | tactile response |
| Section movement | ~600–900ms | story transition, not scrolljacking |

No excessive gradients, fake glass, purple glowing AI cards, endless chip labels, 3-column feature galleries, or academic-density copy.

## Storyboard: precise sections and behavior

### 01 Hero — An anatomical subject invites interaction

Large warm canvas, minimal floating distractions, SUTRYN wordmark left, "Technology / Vision / Applications / Company" navigation and working prototype CTA. Editorial headline **The operating room's second sight.** Supporting text: "We're building an intelligence layer that understands procedural context, connects critical moments to their evidence, and puts relevant anatomy within reach." Single dominant realistically shaded 3D anatomical reference on the right, occupying ~55–65% on widescreen. It is a *real rendered asset* with orbit, structure focus, reset, and fallback poster. Avoid impossible superhuman live diagnosis overlays. If it displays simulation context, add a short simulation label.

**Interaction:** Select an anatomical region to focus mesh and reveal a concise truthful explanation. Keyboard-accessible buttons offer the same action; no WebGL → use poster and text.

### 02 Problem — Surgical moments are easy to lose

Headline: **Surgery unfolds in moments. Understanding shouldn't disappear with them.**

Use a single visual sequence of changing surgical moments with a timeline graphic. Scroll changes the selected illustration/video timestamp, not clinical truth. Under 65 words of supporting text. Don't introduce a row of generic pain-point cards.

### 03 Product theater — Show real behavior

Transition to a full-width dark stage: dominant **real** video player, synchronized procedural context timeline, available 3D reference, slim evidence inspector. User selects a supported video and sees processing, detected phase, source-linked moments, and an unknown/failure state. The product stage must use real backend output where available; if only illustrative, label explicitly and do not pretend data is live. Important: seek, play, select, reset and query should actually work.

### 04 Three capability chapters on one canvas

Use one shared visual stage with chapter controls:
- **SIGHT — Understand the scene.** Recognize supported procedural context and retrieve relevant *reference* anatomy.
- **MEMORY — Find the moment.** Locate prior relevant observations and navigate to original recording timestamps.
- **SENTINEL — Know what needs confirmation.** Offer context-triggered review checkpoints with reason and source rather than automatic treatment suggestions.

Selection changes the *same* media illustration and explanation. Do not create isolated generic cards or fabricate alerts.

### 05 Evidence — Intelligence you can inspect

Headline: **Intelligence you can inspect.** Click a finding, jump to the cited video time, reveal supporting transcript/visual excerpt and uncertainty. Show a genuine 'not found' and 'source not ready' state. This is the credibility chapter; it should contain a real workflow interaction, not marketing numbers.

### 06 Vision — Surgical knowledge should accumulate

Headline: **What if surgical experience could become shared intelligence?** Describe accessible context, memory, learning, possible future validations in two short paragraphs. Avoid unverified medical outcomes.

### 07 Closing — One clear action

Headline: **See what the operating room can remember.** "Explore Sutryn" opens actual working product route; "Contact" opens an actual working contact path. No dead CTA. Relevant attribution and clear prototype/simulation status.

## Product application: related brand, different information architecture

- App should prioritize medical media and evidence, not oversized display serif everywhere.
- Desktop: compact case navigation, dominant source video, aligned timeline, optional resizable 3D reference, right evidence inspector. Fast and keyboard navigable.
- Mobile: replay and evidence drawer, not the desktop app reduced to thumbnail-size columns.
- Navigation/state: actual selected case, processing status, phase, cite spans, active checkpoint, error/unknown, model load.
- Motion only signals cause/effect (selection→focus, source→seek, processing→ready); no perpetual decorative motion near important content.

## Accessibility, responsiveness and performance gates

Test 1440, 1024, 768, 390, 320px and at 200% zoom. Validate no horizontal scroll, text overlap, CTA clipping or lost navigation. Keyboard and focus-visible for all media/3D alternatives. Honor prefers-reduced-motion, don't block native scroll. Pass WCAG AA contrast where applicable. Prioritize lazy-loading and compression for GLB and video; use static poster until content visible. Verify actual animation and playhead state in browser, not screenshots alone.

## Non-negotiable design review process

1. Inspect Mosaic site and this spec; produce **two materially different compositions** with a clear selection rationale.
2. Prepare a responsive storyboard for every section (mobile ≠ desktop scaled down).
3. Founder reviews and selects composition before heavy animation or component integration.
4. Build semantic, functional layout in IBM Bob; run in browser.
5. Capture before/after images at key viewports, light/dark where supported. Review typography, media framing, whitespace, navigation, and clarity.
6. Only then add sophisticated interactions, GLB and motion; re-run performance, accessibility and functional QA.
7. No "looks premium" sign-off without screenshots and working CTA/interaction evidence.

## Recommended IBM Bob Plan prompt

"Use this approved Sutryn creative brief and the live Mosaic Intelligence site as references. Before generating React, produce a section-by-section visual teardown: type pairing, color usage, whitespace ratios, media hierarchy, camera/light/material design for the anatomy stage, narrative scroll transitions, interaction states, and responsive geometry. Design two distinct desktop+mobile compositions. Do not ship generic card grids, gradient backgrounds, fake product stats or an academic UI. Once reviewed, implement incrementally against real case state, run mobile/desktop browser QA, and capture screenshot comparisons. Report imperfections instead of calling an untested page done."

## Truth boundary

Mosaic's publicly described appearance inspires the palette, typographic direction, and chapter experience. The specific numbers, spacing, accent, 3D scene and copy above are **Sutryn proposals** and should be adjusted by actual design review; they are not claimed pixel measurements of Mosaic.
