# Sutryn — The operating room's second sight

**Surgical intelligence for recorded training sessions.** Sutryn connects procedural observations,
case-bounded evidence retrieval, interactive reference anatomy, human-reviewed checkpoints and
durable session reports in one continuous workspace — built for surgical education and procedural
review on **recorded sessions** (real-time operating-room assistance is our development direction,
not a current capability).

> **Scope:** For research, education and evaluation. Not intended for clinical decision-making.
> Do not upload identifiable patient data. Reference anatomy is BodyParts3D/Anatomography (DBCLS,
> CC BY 4.0) and is never patient-specific.

## What works today

- **Precision review player** — byte-range streaming, source-accurate timeline, keyframe markers,
  frame capture with frozen source identity.
- **Deterministic analysis** — FFmpeg scene-shift and audio-track events with exact source
  timestamps, independent of any AI provider.
- **Procedural context** — a validated activity state at any playhead position, with explicit
  uncertainty when evidence is insufficient.
- **Case-bounded retrieval** — SQLite FTS5 search over one case's records; honest empty results.
- **Sentinel review** — educator-defined checkpoints with supporting evidence, optimistic-concurrency
  decisions and append-only history.
- **Session briefings & reports** — editable briefing; deterministic, immutable report revisions with
  JSON and human-readable exports.
- **Ask Sutryn (typed commands)** — allowlisted workspace tools (play/pause/seek/search/capture/
  anatomy/report) where every action is acknowledged only after the application verifies the actual
  effect.
- **Evidence provenance** — every observation carries an explicit kind: `live_model`,
  `deterministic`, `human`, `qa_fixture` or `unverified`. Only live-model output counts as AI
  evidence; test fixtures are always visibly badged.

**AI status:** visual/voice AI uses the Gemini API and is **disabled until you configure a key**.
Without credentials the platform runs fully on deterministic analysis and reports `AI unavailable`
truthfully. Nothing is fabricated.

## Repository layout

```
backend/    FastAPI + SQLModel (SQLite) API, temporal/frames pipelines, provenance, voice adapter
frontend/   React 19 + TypeScript + Vite workspace (Surgical Radiography design system)
docs/       Evaluation results, QA screenshots, submission materials, release notes
test_data/  Self-generated synthetic training fixtures (rights-cleared; gitignored extras excluded)
```

## Quick start

**Prerequisites:** Python 3.12+, Node.js 18+, FFmpeg + FFprobe on PATH.

### Backend

```bash
cd backend
pip install fastapi "uvicorn[standard]" sqlmodel python-multipart aiofiles "pydantic-settings" httpx
cp .env.example .env          # optional: set GEMINI_API_KEY here for live AI
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The API serves `http://127.0.0.1:8000` (interactive docs at `/docs`). The SQLite database and media
store are created on first run; an additive migration pass keeps older local databases compatible.

### Frontend

```bash
cd frontend
npm install
npm run dev                   # http://localhost:5173 (proxies /api, /media and /ws)
```

### Example data

`test_data/` ships small self-generated synthetic training clips (rights-cleared). To ingest the
LASANA example cases (CC BY 4.0, TU Dresden OPARA-1046), see the acquisition, remux and seed
instructions in [`backend/scripts/seed_lasana_examples.py`](backend/scripts/seed_lasana_examples.py).

### Optional live AI

Set `GEMINI_API_KEY` in `backend/.env` (and install `pip install -e ".[ai]"` for the google-genai
extra). With credentials configured, temporal analysis produces live-model observations and the
voice adapter (`/ws/cases/{id}/voice`) activates. Without credentials everything above still works;
the UI reports `AI unavailable` and never counts unverified output as AI evidence.

## Tests

```bash
cd backend && python -m pytest tests/ -q      # 101 tests
cd frontend && npm run build && npm run lint  # typecheck via build, oxlint
```

## Documentation

- Evaluation results & honest limitations: [`docs/evaluation/ws-f-results.md`](docs/evaluation/ws-f-results.md)
- Demonstration provenance & footage intake: [`docs/evaluation/ws-f-results.md`](docs/evaluation/ws-f-results.md) §8
- QA screenshots: [`docs/qa/2026-12-07/`](docs/qa/2026-12-07/)
- Release/integration notes: [`docs/release/`](docs/release/)
- Submission materials: [`docs/submission/`](docs/submission/)

## License & attribution

Application code: all rights reserved by the project owner unless otherwise stated. Media and
dataset attributions are recorded per-asset in the application and in
[`docs/evaluation/ws-f-results.md`](docs/evaluation/ws-f-results.md) (LASANA — CC BY 4.0;
BodyParts3D/Anatomography — CC BY 4.0; synthetic fixtures are project-generated).
