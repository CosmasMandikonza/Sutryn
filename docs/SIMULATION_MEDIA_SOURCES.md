# Rights-Cleared Simulation & Educational Media Guide

Sutryn is a simulation-only development workspace with **no user authentication**. **Never upload real patient footage or unlicensed clinical recordings.**

## Checked-in Synthetic Training Fixtures (`test_data/`)

Generated deterministically via FFmpeg (`libx264`, `yuv420p`, `+faststart`, AAC) with distinct visual scene transitions so automated tests and browser demos prove content-dependent retrieval (not hardcoded timestamps or filenames):

| File | Duration | Audio | Visual content & detected scene cuts |
| --- | --- | --- | --- |
| `royal_society_microrobot_sim_16s.mp4` | 16.0s | AAC 44.1 kHz | **Realistic surgical micro-robotics simulation excerpt** (surgical phantom head + micro-robotic arm demonstration; zero patient data). **License: CC BY 3.0 — The Royal Society**, excerpted (`03:45–04:01`) from Wikimedia Commons `File:Eye_surgery_with_micro-robots_-_The_Royal_Society.webm`. FFmpeg detects 2 real camera/scene transitions at **`2.08s`** (`2080ms`) and **`12.40s`** (`12400ms`). |
| `sutryn_sim_procedure_laparoscopic_12s.mp4` | 12.0s | AAC 44.1 kHz | 3 distinct synthetic procedural training slates (test content only — embedded text is NOT clinical intelligence); FFmpeg detects 2 pixel scene transitions: **`4.0s`** (`bright high-luminance`, Y=215) and **`8.0s`** (`dark low-luminance`, Y=46). |
| `sutryn_sim_procedure_thoracic_10s.mp4` | 10.0s | AAC 44.1 kHz | 2 distinct procedural training slates; FFmpeg detects 1 pixel scene transition: **`6.0s`** (`bright high-luminance`, Y=221); no dark transition. |
| `sutryn_sim_A_8s.mp4` | 8.0s | AAC 44.1 kHz | Infrastructure testsrc2 color bars (`1280×720`) with second counter. |
| `sutryn_sim_B_15s.mp4` | 15.0s | AAC 44.1 kHz | Infrastructure testsrc2 color bars (`854×480`). |
| `sutryn_sim_C_noaudio_5s.mp4` | 5.0s | None | Infrastructure no-audio clip (`640×360`) for verifying honest `no_audio` state. |

## Adding Real Rights-Cleared Educational Surgical Simulation Media

When running live Gemini (`GEMINI_API_KEY`) or VideoDB (`VIDEODB_API_KEY`) evaluations with realistic surgical simulator footage, use only explicitly permissioned or open-licensed non-patient sources:
1. **Box-trainer / synthetic phantom recordings** recorded on dry-lab or silicone laparoscopic simulators (no patient identifiers).
2. **Open-license educational surgical simulation clips** (Creative Commons CC-BY / CC0 from medical education repositories, retaining full attribution).
3. **Academic surgical-AI benchmark datasets** (e.g., CAMMA Cholec80 / CholecT50 under approved institutional/research license — keep local and never redistribute in public Git repositories).

Before uploading non-H.264 recordings, transcode to browser-verified `yuv420p` H.264/AAC per `docs/MEDIA_CODECS.md`.
