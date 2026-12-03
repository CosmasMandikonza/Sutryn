# Rights-Cleared Simulation & Educational Media Guide

Sutryn is a simulation-only development workspace with **no user authentication**. **Never upload real patient footage or unlicensed clinical recordings.**

## Checked-in Synthetic Training Fixtures (`test_data/`)

Generated deterministically via FFmpeg (`libx264`, `yuv420p`, `+faststart`, AAC) with distinct visual scene transitions so automated tests and browser demos prove content-dependent retrieval (not hardcoded timestamps or filenames):

| File | Duration | Audio | Visual content & detected scene cuts |
| --- | --- | --- | --- |
| `royal_society_microrobot_sim_16s.mp4` | 16.0s | AAC-LC 48 kHz stereo | **Ophthalmic phantom / micro-robotics educational demonstration** (non-patient science exhibition demonstration; **not** real surgical footage and **not** proof of AI surgical understanding). See full attribution & pending Wikimedia license-review status below. FFmpeg detects 2 real camera/scene transitions at **`2.08s`** (`2080ms`) and **`12.40s`** (`12400ms`). |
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

## Attribution & Pending License Review — `royal_society_microrobot_sim_16s.mp4`

- **Title:** *Eye surgery with micro-robots | The Royal Society* (published 2023-09-26)
- **Author:** [The Royal Society](https://www.youtube.com/@royalsociety)
- **Original source URL:** https://www.youtube.com/watch?v=I_5zt_JoOMM
- **Wikimedia Commons page:** https://commons.wikimedia.org/wiki/File:Eye_surgery_with_micro-robots_-_The_Royal_Society.webm (uploaded via `video2commons` by `Prototyperspective`)
- **Stated license:** Creative Commons Attribution 3.0 Unported (`CC BY 3.0`) — https://creativecommons.org/licenses/by/3.0
- **License-review status (verified December 2, 2026):** The Wikimedia Commons file currently carries the `{{LicenseReview}}` template (**pending admin confirmation** of the original YouTube CC-BY license). Therefore `test_data/royal_society_microrobot_sim_16s.mp4` is **gitignored and NOT redistributed in this public repository** until independent license confirmation is complete. Recording attribution and review status are persisted explicitly in SQLite (`source_attribution`, `source_license`, `source_url`, `source_notes`, `license_review_status`) rather than inferred from filenames.
- **Local reproduction command (if authorized for local evaluation):**
  ```bash
  ffmpeg -y -ss 00:03:45 -t 16 \
    -i "https://upload.wikimedia.org/wikipedia/commons/c/c8/Eye_surgery_with_micro-robots_-_The_Royal_Society.webm" \
    -vf "scale=1280:-2" -c:v libx264 -pix_fmt yuv420p -profile:v main -crf 28 \
    -movflags +faststart -c:a aac -b:a 64k test_data/royal_society_microrobot_sim_16s.mp4
  ```
- **Modifications made:** Trimmed to a 16.0-second excerpt (`03:45–04:01`), scaled to `1280×720`, and transcoded from WebM to H.264 Main (`avc1.4d401f`, `yuv420p`, `25 fps`, `-movflags +faststart`) + AAC-LC (`mp4a.40.2`, `48 kHz` stereo) for HTML5 playback testing.
- **Truthful scope:** Ophthalmic phantom and micro-robotics **educational demonstration** — contains no patient footage, is not an intraoperative surgical procedure, and does not demonstrate clinical AI inference.
