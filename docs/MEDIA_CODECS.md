# Supported Video Formats and Browser Codecs

Sutryn validates uploaded media on the server with **FFprobe** (`backend/app/services/media_validator.py`) and serves recordings over HTTP byte-range streaming (`GET /media/{case_id}/{filename}`, returning `206 Partial Content` with `Content-Range`).

**Important:** FFprobe validation confirms container readability, a decodable video stream, valid dimensions, and positive duration. It does **not** guarantee that every browser can natively decode every accepted codec in an HTML5 `<video>` element.

## Codec compatibility matrix

| Tier | Container | Video codec | Audio codec | HTML5 browser playback | Notes |
| --- | --- | --- | --- | --- | --- |
| **Browser-verified (Recommended)** | MP4 (`.mp4`) | H.264 / AVC (`h264`, `yuv420p`) | AAC (`aac`) or silent | Chromium, Edge, Firefox, Safari | Tested in Sutryn with real FFmpeg fixtures (`sutryn_sim_A_8s.mp4`, `sutryn_sim_B_15s.mp4`). Use `-movflags +faststart` for fast seeking. |
| **Browser-verified (Recommended)** | WebM (`.webm`) | VP8 (`vp8`), VP9 (`vp9`) | Opus / Vorbis or silent | Chromium, Edge, Firefox, modern Safari | Open web-native codecs with wide HTML5 decode support. |
| **Best-effort (FFprobe-accepted, browser-dependent)** | MP4 (`.mp4`), MOV (`.mov`) | H.265 / HEVC (`hevc`/`h265`), AV1 (`av1`) | AAC / Opus | Depends on browser build, OS, and hardware decoders | Accepted by FFprobe when structurally valid, but playback may fail in browsers lacking HEVC/AV1 support. |
| **Best-effort (FFprobe-accepted, browser-dependent)** | AVI (`.avi`), MOV (`.mov`), Ogg | MPEG-4 Part 2 (`mpeg4`), Theora (`theora`) | Various | Usually **not** natively playable in HTML5 `<video>` | Accepted by FFprobe for diagnostics; transcoding to H.264/AAC MP4 is required for reliable browser playback. |
| **Rejected** | Non-video MIME types (e.g. PDF, text) | None / unknown | Audio-only or corrupt | Rejected (`HTTP 415` or `media_status="failed"`) | Corrupt MP4s with valid magic bytes are saved for diagnostics with `status="failed"` / `media_status="failed"` and are never loaded into `<video>`. |

## Transcoding incompatible recordings for browser playback

Server-side automatic transcoding is not implemented in Milestone 1. To convert an incompatible simulation recording into a browser-verified, seek-friendly MP4 before uploading:

```bash
ffmpeg -i input_recording.mov \
  -c:v libx264 -pix_fmt yuv420p -preset medium -crf 23 \
  -movflags +faststart \
  -c:a aac -b:a 128k \
  output_browser_ready.mp4
```

## Checked-in test fixtures

Both checked-in fixtures in `test_data/` are generated with FFmpeg using browser-verified H.264 (`yuv420p`) + AAC codecs:

- `test_data/sutryn_sim_A_8s.mp4`: MP4, H.264 Main (`yuv420p`, `1280x720`, 25 fps, `+faststart`), AAC audio, `8.0s`, ~270 KB *(re-encoded from `yuv444p` High 4:4:4 Predictive after browser playback verification confirmed `yuv420p` is required for smooth Chromium playback)*
- `test_data/sutryn_sim_B_15s.mp4`: MP4, H.264 Constrained Baseline (`yuv420p`, `854x480`, 25 fps), AAC audio, `15.0s`, ~138 KB

## Media validation vs. AI analysis status

A recording with `media_status: "validated"` (legacy `status: "ready"`) means **only** that FFprobe confirmed a valid media file and the backend can serve byte ranges for playback. It does **not** mean multimodal frame/audio extraction or VideoDB indexing has run (`analysis_status: "not_indexed"` until Issues #6 and #7 are implemented).
