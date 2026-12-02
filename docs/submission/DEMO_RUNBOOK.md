# SUTRYN — Reproducible Live Demo Runbook

Use this exact sequence to reproduce the end-to-end Sutryn workflow on Windows without any hardcoded demo fixtures.

## 1. Prerequisites
- Python 3.11+ (`py -3` or Python 3.14)
- Node.js 20+ (`npm`)
- FFmpeg & FFprobe on `PATH` (WinGet `Gyan.FFmpeg`)
- Optional for live AI observations: set `GEMINI_API_KEY=...` in `backend/.env` (`google-genai` installed via `pip install -e ".[ai]"`). Without it, Sutryn runs deterministic FFmpeg preprocessing + SQLite FTS5 retrieval and honestly reports AI inference as offline.

## 2. Start Backend & Frontend (Two Terminals)

**Terminal 1 — Backend (`http://127.0.0.1:8000`):**
```powershell
.\start-backend.ps1
```
Verify health:
```powershell
curl http://127.0.0.1:8000/health
# Expected: {"status":"ok","service":"sutryn-backend","integrations":{"gemini":"not_configured","videodb":"not_configured"}}
```

**Terminal 2 — Frontend (`http://localhost:5173`):**
```powershell
.\start-frontend.ps1
```

## 3. Live Walkthrough Steps

1. **Create Case:** Open `http://localhost:5173/cases` → click **+ New Case** → enter title (e.g., `Simulation Review A`) and procedure type (`laparoscopic`) → click **Continue to Upload**.
2. **Upload Recording 1:** Drop or browse `test_data/sutryn_sim_procedure_laparoscopic_12s.mp4` (or any browser-verified H.264 `yuv420p` MP4). Confirm chunked upload completes, FFprobe validates duration (`0:12`), and browser navigates to `/cases/:caseId`.
3. **Extract Frames & Index:** Click **Extract frames** under the video stage. Wait ~2 seconds for real FFmpeg frame extraction, audio check, pixel scene-transition detection (`4.0s`, `8.0s`), and automatic SQLite FTS5 indexing.
4. **Verify Playback & Markers:** Click **Play** to confirm continuous playback, pause, then click the diamond scene markers on the source timeline (`00:04.0` and `00:08.0`) or press `ArrowRight`/`ArrowLeft` on the timeline slider.
5. **Upload Recording 2 (Cross-Recording Proof):** Switch the **Cult UI HaloSegmented** control to **Media** → click **Add recording** → upload `test_data/sutryn_sim_procedure_thoracic_10s.mp4` → click **Extract frames**.
6. **Search & Cross-Recording Click-to-Seek:** Switch back to **Evidence** → search `dark low-luminance` → confirm the filmstrip auto-collapses and 1 source citation appears (`0:08.0`, `sutryn_sim_procedure_laparoscopic_12s.mp4`) → **click the citation** → confirm the workspace switches from the 10s clip back to the 12s clip and seeks `<video>` directly to `00:08.0 / 00:12.0`, populating the **Selected Source Moment** card.
7. **Verify Truthful No-Results & Diagnostics:** Search `appendectomy` → confirm `No matching moments found` (explicitly noting absence of a hit does not prove an event did not occur). Click the top **`Media verified · AI offline`** pill to inspect separated **File Validation (FFprobe)**, **Browser Playback**, **SQLite FTS5 Index**, and **AI Inference** status.
8. **Verify Persistence:** Press `F5` (full browser reload) → confirm case, recordings, extracted frames, and FTS5 index survive from SQLite.

## 4. Automated Test Commands
```powershell
cd backend
py -3 -m pytest -v
# Expected: 41 passed

cd ..\frontend
npm run build
npm run lint
# Expected: 0 errors
```
