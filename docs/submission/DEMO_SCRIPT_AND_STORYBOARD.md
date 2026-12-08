# SUTRYN — 3-Minute Narrated Demo Script & Storyboard

**Target length:** `2:45 – 2:55` (strictly ≤ 3:00 per IBM AI Builders Challenge rules)  
**Format:** Live screen capture of the real running Sutryn application (`http://localhost:5173`) with spoken voice-over — zero mocked overlays or pre-rendered fake AI.

---

## Recording Pre-Flight Checklist

1. Start both servers (`start-backend.ps1` on port `8000` with FFmpeg/FFprobe on PATH; `start-frontend.ps1` on port `5173`).
2. Prepare two distinct recordings (e.g., an authorized micro-robotics/phantom demonstration clip and a second distinct training clip — or set `GEMINI_API_KEY` in `backend/.env` first if demonstrating live Gemini visual observations).
3. Set browser window to `1440×900` (100% zoom, clean bookmarks bar hidden).
4. Keep one short corrupt `.mp4` file handy if demonstrating failure honesty.

---

## Shot-by-Shot Storyboard & Voice-Over

| Time | Scene / Screen | On-Screen Action | Narrated Script (Spoken Voice-Over) |
| --- | --- | --- | --- |
| **0:00 – 0:20** | **1. Opening Hook** (`/` or title slide → `/cases`) | Show Sutryn landing/case library, then click **+ New Case**. | *"Surgery unfolds in moments—yet for surgical trainees at smaller hospitals without million-dollar OR towers, reviewing hours of training footage still means scrubbing blindly through raw video. This is Sutryn: the operating room's second sight."* |
| **0:20 – 0:45** | **2. Real Case Creation & Upload** (`/cases/new`) | Create a fresh case (e.g., `"Robotic Training Session"`), drag-and-drop a real MP4 recording, watch real chunked upload progress → FFprobe validation → auto-open `/cases/:id`. | *"Sutryn isn't a hardcoded demo. Every case starts with a real recording uploaded in bounded chunks, validated by FFprobe on our FastAPI and SQLite backend, and streamed with HTTP 206 byte-range seeking."* |
| **0:45 – 1:15** | **3. Real Video Playback & Source Timeline** (`/cases/:id`) | Click **Play** (let video play 4–5 seconds), pause, click a diamond visual-shift marker on the timeline (`00:02.1` / `00:12.4`), and expand **Source keyframes**. | *"Inside our Surgical Radiography workspace, the recording stays dominant. Directly underneath is a source-millisecond timeline plotting real FFmpeg-extracted keyframes and detected visual transitions. Clicking any marker or keyframe jumps directly to that exact source millisecond."* |
| **1:15 – 1:50** | **4. Case-Scoped Evidence Search & Cross-Recording Click-to-Seek** (`/cases/:id`, Evidence tab) | Type a real query into the Evidence search bar (e.g., `"mid-luminance"` or a live Gemini query if `GEMINI_API_KEY` is active). Watch the filmstrip auto-collapse, click the retrieved citation, show the **Selected Source Moment** card + `Relevance ≠ clinical truth` note, then run a query hitting the **second** recording in the same case to show automatic recording switch + seek. | *"Now watch Memory search in action. Every observation—whether deterministic visual transitions or Gemini multimodal frame-and-audio descriptions when configured—is indexed per case in SQLite FTS5 with strict case isolation. Clicking a citation opens its provenance and uncertainty context and jumps straight to the exact timestamp—even switching automatically across recordings in the same case."* |
| **1:50 – 2:15** | **5. Truthful Unknown, No-Results & Failure States** (`/cases/:id`) | Query an unrelated term (`"cardiac bypass"`) → show **`No matching moments found`** (*"Absence of a search hit does not prove an event did not occur"*). Click the top **`Media verified · AI offline`** pill to expand **Diagnostics**, showing FFprobe validation vs browser playback vs Gemini configuration state honestly. | *"In medical software, honesty matters as much as speed. An unrelated query returns 'no matching moments found' without claiming an event didn't occur. When AI credentials aren't configured, Sutryn never fabricates clinical phases or diagnoses—it tells you plainly and keeps diagnostics one click away."* |
| **2:15 – 2:35** | **6. Architecture, Responsive Mobile & IBM Bob Provenance** (quick 390px view or slide) | Show the clean 390px mobile responsive view (or Slide 4 Architecture & Bob provenance). | *"The core full-stack foundation—case CRUD, chunked uploads, FFprobe validation, byte-range streaming, and React routing—was built with IBM Bob, and extended with FFmpeg preprocessing, FTS5/Gemini/VideoDB adapters, and this Surgical Radiography UI, backed by 41 automated tests and zero-overflow desktop and mobile QA."* |
| **2:35 – 2:55** | **7. AI for Good Impact & Closing** (Closing slide) | Show Slide 8 (AI for Good beneficiary + roadmap: reference 3D anatomy & human-reviewed Sentinel checkpoints). | *"Our goal is accessible, evidence-grounded surgical learning for trainees everywhere—on an ordinary laptop, with zero black-box clinical guesses. Sutryn: see what the operating room can remember."* |

---

## Update (2026-12-08): demonstration case change

Record the demo against the **"Laparoscopic Trainer — Synthetic Fixture"**
case (self-generated footage, no third-party rights dependencies) rather
than the interview-style robotics clip. During recording, state honestly:
- "AI offline" appears when no Gemini key is configured — deterministic
  pixel/audio analysis and provenance-badged evidence still run.
- Reference anatomy is generic and not procedure-matched; it is opt-in.
- Voice: with no server key the dock shows the honest offline message; the
  typed tool dock executes the identical allowlisted tools on camera.
