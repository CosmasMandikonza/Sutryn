# Cases Library (`/cases`) Visual Refinement Plan

**Status:** Parallel design plan (Issue #13 / #14 workstream). Does **not** block Issue #6/#7 pipeline delivery.  
**Governing specs:** `docs/design/COMPONENT_SELECTION_AND_SCREEN_BLUEPRINT.md` and `docs/design/MOSAIC_CREATIVE_BRIEF.md`.

## Why the Current `/cases` Screen Needs Refinement

The Milestone 1 `/cases` screen (`screenshots/cases_1440.png`, `screenshots/cases_390.png`) is clean and responsive, but visually generic:
- Each case renders only a plain white bordered box with title, procedure text, and date — identical to a generic SaaS list.
- Recordings lack visual anchors (no real poster thumbnail from the uploaded footage), no asset count, no duration, and no distinction between validated media, preprocessed frames, AI-indexed memory, or failed uploads.

## Source-Backed Component & Hierarchy Specification

Per `COMPONENT_SELECTION_AND_SCREEN_BLUEPRINT.md` Section 3 ("Case library `/cases`"):

1. **Header & Action Strip (Editorial restraint, not a KPI dashboard):**
   - `Instrument Serif` title (`Cases`) + concise single-line subtitle in `Inter Tight`.
   - Primary CTA (`+ New Case`) top-right on desktop, full-width or aligned below on 390px mobile.
   - Real client/server title & procedure filter input shown **only when `cases.length > 0`** (no fabricated "4,382 analyzed cases" counters or decorative metric tiles).
2. **Optional Single Featured Case Preview (P1 — Cult UI Cutout Card, Vite-adapted):**
   - Display **at most one** featured recent case that has a real extracted frame poster (`artifact_url` from Issue #6's frame at `0 ms`) — never turn every case into a grid of oversized rounded cards.
   - Must adapt Cult UI's `next/image` reference to native `<img>` with `aspect-video object-cover` and an accessible fallback poster when a case has no processed frames yet.
   - Keyboard focusable action routes directly to `/cases/:id`.
3. **Structured Case Rows (Primary View — Custom List Rows):**
   - Each row displays real backend-derived data only (via a lightweight `GET /api/cases` summary extension or batched asset summary):
     - **Real 16:9 poster thumbnail** (`96×54px` on desktop, `72×40px` on mobile) from the latest recording's first FFmpeg-extracted frame (`0 ms`), or a restrained dark-stage icon placeholder (`▷`) if no frame is extracted yet.
     - **Case title** (`Inter Tight` semibold) + **procedure profile** (`ui-monospace` muted).
     - **Real recording metadata** (`ui-monospace`, tabular numerals): recording count (`2 recordings`), total duration (`0:23`), and honest dual status badges (`MEDIA VALIDATED` / `VALIDATION FAILED` + `PREPROCESSED · NO AI` / `NOT INDEXED` / `INDEXED`).
     - **Created date** right-aligned.
   - Hairline structural dividers (`--color-divider`), subtle hover elevation, clear keyboard focus ring (`focus-visible`).
4. **Empty State:**
   - Restrained dark-stage preview frame + `"No cases yet"` + supported browser codec note (`MP4 H.264 / WebM VP8/VP9`) + primary `"Create your first case"` CTA.
5. **Palette & Typography Alignment (Issue #13 gate):**
   - Adopt the Mosaic-inspired warm porcelain canvas (`#F1EFEC`), crisp paper surface (`#FFFFFF`), ink (`#1B1B1B`), dark video theater (`#151718`), and restrained Sutryn slate-teal accent (`#668E9B`) once founder approves the side-by-side palette comparison in Issue #13.
6. **Verification Gate before Merging `/cases` Redesign:**
   - Capture 1440px and 390px browser screenshots showing populated real cases (with real extracted frame posters), empty state, and failed-validation badge; verify `scrollWidth === clientWidth` with zero global `overflow-x: hidden` and full keyboard tab navigation.
