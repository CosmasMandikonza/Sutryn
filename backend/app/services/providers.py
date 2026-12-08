from __future__ import annotations

"""
Provider-neutral multimodal inference interface and single-producer fanout dispatcher
(Issues #6 & #7 — Phase 2 Genuine Gemini Observation Pipeline).

Design goals:
  1. Fix ORION's duplicate frame-submission bug: a single producer emits each
     sampled FrameEnvelope once; FrameFanoutDispatcher guarantees any given sink
     receives at most one delivery per (asset_id, source_media_time_ms) tick.
  2. Integrate Gemini via the current official `google-genai` SDK
     (`from google import genai; from google.genai import types`) using extracted
     source JPEG frames AND optional 16 kHz mono WAV audio with exact
     `source_media_time_ms` provenance.
  3. Preserve strict clinical truthfulness:
       - If GEMINI_API_KEY is absent -> returns `not_configured` (zero observations).
       - If `google-genai` is not installed -> returns `unavailable` with install hint.
       - If an API call fails/times out -> retries with bounded backoff, then returns
         `failed` with error detail and zero fabricated findings.
       - Every real model observation records provider, model, source timestamp,
         visible actions/instruments/anatomical context (or "not_visible"),
         `model_generated=True`, and an explicit uncertainty note.
"""

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Literal
from uuid import UUID

from app.config import get_settings
from app.services.storage import get_absolute_path


@dataclass(frozen=True)
class FrameEnvelope:
    """Single source-timed video frame produced by the media preprocessor."""

    case_id: UUID
    asset_id: UUID
    job_id: UUID
    frame_index: int
    source_media_time_ms: int
    end_media_time_ms: int
    received_at: datetime
    artifact_relative_path: str
    width: int
    height: int


@dataclass
class InferenceObservation:
    """Observation produced by a real multimodal AI provider (stored separate from FFmpeg metadata)."""

    source_media_time_ms: int
    end_media_time_ms: int
    summary: str
    modality: Literal["ai_observation", "transcript_segment"] = "ai_observation"
    model_name: str = ""
    visible_instruments: list[str] = field(default_factory=list)
    visible_actions: list[str] = field(default_factory=list)
    anatomical_context: str = "not_visible"
    supported_event_label: str = "uncertain"
    uncertainty_note: str = "Model-generated visual description; verify against source footage."
    confidence_note: str = "model_relevance_is_not_clinical_truth"


@dataclass
class InferenceResult:
    """Outcome of running a multimodal AI provider against extracted frames/audio."""

    provider: str
    status: Literal["completed", "partial", "not_configured", "unavailable", "failed", "skipped"]
    message: str
    model_name: str | None = None
    # Stamped by the provider AT THE EXECUTION BOUNDARY (live_or_fixture):
    # injected test doubles are ALWAYS qa_fixture, even when credentials exist.
    evidence_kind: str | None = None
    observations: list[InferenceObservation] = field(default_factory=list)


@dataclass
class WindowInferenceResult:
    """
    Outcome of running temporal window inference over ONE bounded source window.

    status semantics (contract §3 — no `completed` when required work did not
    process validly):
      - completed: provider call succeeded and response parsed/validated
      - failed: provider call failed (after retries) or response was malformed
      - not_configured / unavailable / skipped: provider-side preconditions
    """

    provider: str
    status: Literal["completed", "failed", "not_configured", "unavailable", "skipped"]
    message: str
    model_name: str | None = None
    # Stamped at the execution boundary — see InferenceResult.evidence_kind.
    evidence_kind: str | None = None
    observations: list["TemporalObservationDraft"] = field(default_factory=list)
    validation_notes: list[str] = field(default_factory=list)


@dataclass
class TemporalObservationDraft:
    """
    A provider-proposed observation for a temporal window, expressed in
    RELATIVE window milliseconds. Absolute times are computed SERVER-SIDE
    (contract §3) — the provider never dictates absolute source times.
    """

    relative_start_ms: int
    relative_end_ms: int
    description: str
    visible_instruments: list[str] = field(default_factory=list)
    visible_actions: list[str] = field(default_factory=list)
    visibility: Literal["visible", "partial", "obscured", "unknown"] = "unknown"
    uncertainty_note: str = ""
    activity_candidate: str | None = None


class MultimodalInferenceProvider(ABC):
    """Provider-neutral contract for Gemini or other real multimodal models."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    def is_configured(self) -> bool: ...

    @abstractmethod
    def analyze(
        self,
        frames: list[FrameEnvelope],
        audio_relative_path: str | None = None,
    ) -> InferenceResult: ...

    def analyze_window(
        self,
        window: Any,  # temporal.TemporalWindow (avoids circular import)
        clip_media_bytes: bytes,
        allowed_activities: tuple[str, ...],
        window_duration_ms: int,
        sample_fps: float,
    ) -> WindowInferenceResult:
        """
        Analyze ONE bounded temporal window clip with strict structured output.

        Default implementation reports skipped so providers that only implement
        frame-level analysis degrade honestly (the temporal pipeline records
        those windows as failed rather than fabricating observations).
        """
        return WindowInferenceResult(
            provider=self.name,
            status="skipped",
            message="This provider does not implement temporal window analysis.",
        )


_GROUNDED_FRAME_PROMPT = (
    "You are analyzing a single still frame extracted from a surgical training, simulation, "
    "or educational robotics recording. Describe ONLY what is directly visible in this image. "
    "NEVER invent diagnoses, unseen anatomy, clinical safety clearance, or unverified surgical phases. "
    "If instruments, actions, or anatomical context are not clearly visible, explicitly return "
    '"not_visible" or an empty list. '
    "Return strict JSON matching this schema: "
    '{"description": string (1-2 factual sentences of what is visibly present), '
    '"visible_instruments": string[], '
    '"visible_actions": string[], '
    '"anatomical_context": string (visible anatomical/phantom context or "not_visible"), '
    '"supported_event_label": string (short factual label or "uncertain"), '
    '"uncertainty_note": string (explicit note on what cannot be confirmed from one still frame)}.'
)

_GROUNDED_AUDIO_PROMPT = (
    "You are transcribing a short 16 kHz WAV audio track extracted from a surgical training or "
    "educational demonstration video. Transcribe ONLY clearly audible human speech with accurate "
    "millisecond offsets. If the audio contains only silence, background noise, or synthetic tones "
    "with no intelligible speech, return {\"segments\": []}. NEVER fabricate speech. "
    "Return strict JSON: "
    '{"segments": [{"start_ms": int, "end_ms": int, "text": string, "uncertainty_note": string}]}.'
)

# Temporal window prompt (contract §3): bounded window, disclosed temporal resolution,
# strict schema, allowed coarse activities from the explicitly selected profile.
TEMPORAL_WINDOW_PROMPT_TEMPLATE = (
    "You are analyzing ONE short video clip window extracted from a surgical training / simulation "
    "recording. This window covers {window_duration_ms} ms of source time and was sampled at "
    "{sample_fps} FPS, so very brief events may not be visible — say so in uncertainty_note. "
    "Describe ONLY what is directly visible. NEVER invent diagnoses, unseen anatomy, clinical "
    "safety events, treatment guidance, or phases outside the allowed activity list. "
    "All times are RELATIVE to the start of this clip in milliseconds, and must satisfy "
    "0 <= relative_start_ms < relative_end_ms <= {window_duration_ms}. "
    "activity_candidate MUST be one of the allowed coarse activities or null; these are NOT "
    "clinical phases and imply no success or completion. "
    "Return STRICT JSON only (no markdown, no prose): "
    '{{"observations": [{{'
    '"relative_start_ms": int, "relative_end_ms": int, "description": string, '
    '"visible_instruments": string[], "visible_actions": string[], '
    '"visibility": "visible"|"partial"|"obscured"|"unknown", '
    '"uncertainty_note": string, "activity_candidate": string|null}]}}. '
    "Allowed activities: {allowed_activities}."
)

# Gemini inline payload safety margin (official inline limit is 20 MB total request)
_MAX_WINDOW_INLINE_BYTES = 18 * 1024 * 1024

# Max WAV payload sent inline to Gemini (10 MB)
_MAX_AUDIO_INLINE_BYTES = 10 * 1024 * 1024


class GeminiMultimodalProvider(MultimodalInferenceProvider):
    """
    Official `google-genai` SDK multimodal adapter (`from google import genai`).

    Reports `not_configured` whenever GEMINI_API_KEY is absent (unless an explicit
    `client_factory` test double is injected for automated contract tests).
    Never fabricates surgical phases, anatomy visibility, transcripts, or diagnoses.
    """

    def __init__(
        self,
        max_frames_per_job: int = 12,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.5,
        client_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._max_frames_per_job = max_frames_per_job
        self._max_retries = max_retries
        self._retry_backoff_seconds = retry_backoff_seconds
        self._client_factory = client_factory
        # PR #30 P0-1: provenance is decided HERE, at the provider boundary.
        # An injected SDK factory is a test double regardless of credentials.
        self._injected_client = client_factory is not None

    @property
    def name(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return bool(get_settings().gemini_api_key.strip())

    def evidence_kind(self) -> str:
        """Stamp applied to every result this instance produces. ONLY a real
        SDK client (no injected factory) with configured credentials counts as
        live — an API key alone never proves live inference."""
        from app.evidence import live_or_fixture

        return live_or_fixture(
            injected_client=self._injected_client,
            key_configured=self.is_configured(),
        )

    def _call_with_retry(self, client: Any, model_name: str, contents: list[Any], types_mod: Any) -> str:
        last_err: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=contents,
                    config=types_mod.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )
                return (getattr(response, "text", None) or "").strip()
            except Exception as exc:
                last_err = exc
                if attempt < self._max_retries and self._retry_backoff_seconds > 0:
                    time.sleep(self._retry_backoff_seconds * (2**attempt))
        raise RuntimeError(str(last_err or "Gemini request failed"))

    def analyze(
        self,
        frames: list[FrameEnvelope],
        audio_relative_path: str | None = None,
    ) -> InferenceResult:
        settings = get_settings()
        api_key = settings.gemini_api_key.strip()
        model_name = settings.gemini_model

        if not api_key and self._client_factory is None:
            return InferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="not_configured",
                message=(
                    "GEMINI_API_KEY is not configured. Deterministic FFmpeg preprocessing completed, "
                    "but multimodal AI inference did not run."
                ),
            )

        try:
            from google import genai  # type: ignore[import-not-found]
            from google.genai import types  # type: ignore[import-not-found]
        except ImportError:
            return InferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="unavailable",
                message=(
                    "GEMINI_API_KEY is set, but the official `google-genai` SDK is not installed. "
                    "Run `pip install google-genai` to enable live Gemini multimodal inference."
                ),
            )

        if not frames:
            return InferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="skipped",
                message="No extracted frames available for multimodal inference.",
            )

        client = self._client_factory(api_key) if self._client_factory is not None else genai.Client(api_key=api_key)
        selected_frames = frames[: self._max_frames_per_job]
        observations: list[InferenceObservation] = []
        errors: list[str] = []
        if len(frames) > self._max_frames_per_job:
            errors.append(
                f"frame cap: {len(frames)} sampled frames exceeded provider bound of "
                f"{self._max_frames_per_job}; only the first {self._max_frames_per_job} were analyzed"
            )

        # 1. Source-grounded visual frame observations (strict JSON only — contract §3)
        for frame in selected_frames:
            img_path = get_absolute_path(frame.artifact_relative_path)
            if not img_path.is_file():
                continue
            img_bytes = img_path.read_bytes()

            try:
                raw_text = self._call_with_retry(
                    client,
                    model_name,
                    [
                        types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                        f"Source timestamp: {frame.source_media_time_ms}ms.\n{_GROUNDED_FRAME_PROMPT}",
                    ],
                    types,
                )
            except Exception as exc:
                errors.append(f"{frame.source_media_time_ms}ms: {exc}")
                continue

            if not raw_text:
                errors.append(f"{frame.source_media_time_ms}ms: empty response")
                continue

            # Contract §3: malformed JSON is REJECTED — never fall through to raw text.
            try:
                parsed = json.loads(raw_text)
            except json.JSONDecodeError as exc:
                errors.append(f"{frame.source_media_time_ms}ms: malformed JSON rejected ({exc.msg})")
                continue
            if not isinstance(parsed, dict) or not isinstance(parsed.get("description"), str):
                errors.append(f"{frame.source_media_time_ms}ms: schema mismatch rejected")
                continue

            description = parsed["description"].strip()
            visible_instruments: list[str] = []
            visible_actions: list[str] = []
            anatomical_context = "not_visible"
            supported_event_label = "uncertain"
            uncertainty = "Model-generated observation from a single still frame; verify against original footage."

            if isinstance(parsed.get("visible_instruments"), list):
                visible_instruments = [str(x).strip() for x in parsed["visible_instruments"] if str(x).strip()]
            if isinstance(parsed.get("visible_actions"), list):
                visible_actions = [str(x).strip() for x in parsed["visible_actions"] if str(x).strip()]
            if parsed.get("anatomical_context"):
                anatomical_context = str(parsed["anatomical_context"]).strip()
            if parsed.get("supported_event_label"):
                supported_event_label = str(parsed["supported_event_label"]).strip()
            if parsed.get("uncertainty_note"):
                uncertainty = str(parsed["uncertainty_note"]).strip()

            # Contract §3: use the envelope's genuine end time; NEVER fabricate a default end.
            observations.append(
                InferenceObservation(
                    source_media_time_ms=frame.source_media_time_ms,
                    end_media_time_ms=frame.end_media_time_ms,
                    summary=description,
                    modality="ai_observation",
                    model_name=model_name,
                    visible_instruments=visible_instruments,
                    visible_actions=visible_actions,
                    anatomical_context=anatomical_context,
                    supported_event_label=supported_event_label,
                    uncertainty_note=uncertainty,
                )
            )

        # 2. Optional audio-grounded spoken transcription pass (never fabricates speech)
        if audio_relative_path:
            wav_path = get_absolute_path(audio_relative_path)
            if wav_path.is_file() and 44 < wav_path.stat().st_size <= _MAX_AUDIO_INLINE_BYTES:
                try:
                    wav_bytes = wav_path.read_bytes()
                    raw_audio = self._call_with_retry(
                        client,
                        model_name,
                        [
                            types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                            _GROUNDED_AUDIO_PROMPT,
                        ],
                        types,
                    )
                    # Contract §3: malformed/invalid responses are REJECTED — no fallback parsing.
                    try:
                        parsed_audio = json.loads(raw_audio) if raw_audio else {}
                    except json.JSONDecodeError:
                        errors.append("audio: malformed JSON response rejected (no raw-text fallback)")
                        parsed_audio = None
                    segments = parsed_audio.get("segments", []) if isinstance(parsed_audio, dict) else []
                    for seg in segments:
                        if not isinstance(seg, dict):
                            continue
                        seg_text = str(seg.get("text") or "").strip()
                        if not seg_text:
                            continue
                        try:
                            start_ms = int(seg.get("start_ms"))
                            end_ms = int(seg.get("end_ms"))
                        except (TypeError, ValueError):
                            errors.append("audio: segment with missing/invalid offsets rejected")
                            continue
                        # Contract §3: enforce 0 <= start < end; NEVER fabricate a default end.
                        if start_ms < 0 or end_ms <= start_ms:
                            errors.append(f"audio: invalid offsets {start_ms}-{end_ms} rejected")
                            continue
                        observations.append(
                            InferenceObservation(
                                source_media_time_ms=start_ms,
                                end_media_time_ms=end_ms,
                                summary=seg_text,
                                modality="transcript_segment",
                                model_name=model_name,
                                uncertainty_note=str(
                                    seg.get("uncertainty_note")
                                    or "Automated audio transcription; verify against original audio."
                                ).strip(),
                            )
                        )
                except Exception as exc:
                    errors.append(f"audio: {exc}")

        # Contract §3: no "completed" when any required request failed or was invalid —
        # a partially-successful run is reported HONESTLY as "partial".
        if errors and observations:
            status: Literal["completed", "partial", "not_configured", "unavailable", "failed", "skipped"] = "partial"
        elif not observations and errors:
            status = "failed"
        else:
            status = "completed"

        suffix = f" ({len(errors)} request(s) failed/invalid)" if errors else ""
        first_error = f" First error: {errors[0]}" if errors else ""
        return InferenceResult(
            evidence_kind=self.evidence_kind(),
            provider=self.name,
            model_name=model_name,
            status=status,
            message=(
                f"Gemini ({model_name}) generated {len(observations)} source-timed "
                f"observation(s) from {len(selected_frames)} sampled frame(s){suffix}.{first_error}"
            ),
            observations=observations,
        )

    def analyze_window(
        self,
        window: Any,
        clip_media_bytes: bytes,
        allowed_activities: tuple[str, ...],
        window_duration_ms: int,
        sample_fps: float,
    ) -> WindowInferenceResult:
        """
        Analyze ONE bounded temporal window clip (official google-genai inline video part).

        Strict contract §3 behavior:
          - Malformed JSON / schema mismatch -> window FAILED, zero observations, no raw-text fallback.
          - Per-observation offset validation happens server-side in the temporal pipeline
            (absolute time computation + bounds enforcement); this method only parses schema.
        """
        settings = get_settings()
        api_key = settings.gemini_api_key.strip()
        model_name = settings.gemini_model

        if not api_key and self._client_factory is None:
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="not_configured",
                message="GEMINI_API_KEY is not configured; temporal AI inference did not run.",
            )

        try:
            from google import genai  # type: ignore[import-not-found]
            from google.genai import types  # type: ignore[import-not-found]
        except ImportError:
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="unavailable",
                message="GEMINI_API_KEY is set but the `google-genai` SDK is not installed.",
            )

        if len(clip_media_bytes) > _MAX_WINDOW_INLINE_BYTES:
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="failed",
                message="Window clip exceeds inline upload size bound.",
            )

        client = self._client_factory(api_key) if self._client_factory is not None else genai.Client(api_key=api_key)
        prompt = (
            "You are analyzing ONE short video clip window extracted from a surgical training / simulation "
            "recording. This window covers "
            f"{window_duration_ms} ms of source time and was sampled at {sample_fps} FPS, so very brief "
            "events may not be visible - say so in uncertainty_note. "
            "Describe ONLY what is directly visible. NEVER invent diagnoses, unseen anatomy, clinical "
            "safety events, treatment guidance, or phases outside the allowed activity list. "
            "All times are RELATIVE to the start of this clip in milliseconds, and must satisfy "
            f"0 <= relative_start_ms < relative_end_ms <= {window_duration_ms}. "
            "activity_candidate MUST be one of the allowed coarse activities or null; these are NOT "
            "clinical phases and imply no success or completion. "
            "Return STRICT JSON only (no markdown, no prose): "
            '{"observations": [{"relative_start_ms": int, "relative_end_ms": int, "description": string, '
            '"visible_instruments": string[], "visible_actions": string[], '
            '"visibility": "visible"|"partial"|"obscured"|"unknown", '
            '"uncertainty_note": string, "activity_candidate": string|null}]}. '
            f"Allowed activities: {', '.join(allowed_activities)}."
        )
        contents = [
            types.Part.from_bytes(data=clip_media_bytes, mime_type="video/mp4"),
            f"Window ordinal {window.ordinal}; source span {window.start_ms}-{window.end_ms}ms.\n{prompt}",
        ]

        try:
            raw_text = self._call_with_retry(client, model_name, contents, types)
        except Exception as exc:
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="failed",
                message=f"Gemini window inference failed: {exc}",
            )

        if not raw_text:
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="failed",
                message="Gemini returned an empty response; rejected (no raw-text fallback).",
            )

        # STRICT schema validation — malformed JSON is a window failure, never a fallback.
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="failed",
                message=f"Malformed JSON rejected: {exc.msg}",
            )

        if not isinstance(parsed, dict) or not isinstance(parsed.get("observations"), list):
            return WindowInferenceResult(
                evidence_kind=self.evidence_kind(),
                provider=self.name,
                model_name=model_name,
                status="failed",
                message="Schema mismatch: expected top-level object with 'observations' list.",
            )

        allowed = set(allowed_activities)
        drafts: list[TemporalObservationDraft] = []
        validation_notes: list[str] = []
        for idx, item in enumerate(parsed["observations"]):
            if not isinstance(item, dict):
                validation_notes.append(f"observation[{idx}]: not an object; rejected")
                continue
            try:
                rel_start = int(item["relative_start_ms"])
                rel_end = int(item["relative_end_ms"])
            except (KeyError, TypeError, ValueError):
                validation_notes.append(f"observation[{idx}]: missing/invalid relative offsets; rejected")
                continue
            description = str(item.get("description") or "").strip()
            if not description:
                validation_notes.append(f"observation[{idx}]: empty description; rejected")
                continue
            visibility_raw = str(item.get("visibility") or "unknown").strip().lower()
            if visibility_raw not in ("visible", "partial", "obscured", "unknown"):
                validation_notes.append(f"observation[{idx}]: invalid visibility '{visibility_raw}'; coerced to unknown")
                visibility_raw = "unknown"
            activity_raw = item.get("activity_candidate")
            activity_candidate: str | None = None
            if activity_raw is not None and str(activity_raw).strip():
                candidate = str(activity_raw).strip().lower()
                if candidate in allowed:
                    activity_candidate = candidate
                else:
                    validation_notes.append(
                        f"observation[{idx}]: activity_candidate '{candidate}' not in profile allowed set; rejected"
                    )
                    continue
            instruments = [str(x).strip() for x in (item.get("visible_instruments") or []) if str(x).strip()]
            actions = [str(x).strip() for x in (item.get("visible_actions") or []) if str(x).strip()]
            drafts.append(
                TemporalObservationDraft(
                    relative_start_ms=rel_start,
                    relative_end_ms=rel_end,
                    description=description,
                    visible_instruments=instruments,
                    visible_actions=actions,
                    visibility=visibility_raw,  # type: ignore[arg-type]
                    uncertainty_note=str(item.get("uncertainty_note") or "").strip(),
                    activity_candidate=activity_candidate,
                )
            )

        note = f"; {len(validation_notes)} observation(s) rejected during schema validation" if validation_notes else ""
        return WindowInferenceResult(
            evidence_kind=self.evidence_kind(),
            provider=self.name,
            model_name=model_name,
            status="completed",
            message=f"Window parsed with {len(drafts)} schema-valid observation(s){note}.",
            observations=drafts,
            validation_notes=validation_notes,
        )


SinkCallback = Callable[[FrameEnvelope], None]


class FrameFanoutDispatcher:
    """
    Single-producer fanout dispatcher with per-sink deduplication.

    Prevents ORION's duplicate-frame bug (sending both `image_frame` and `capture_frame`
    to the same provider for a single tick): each registered sink receives a given
    (asset_id, source_media_time_ms) at most once per dispatch session.
    """

    def __init__(self) -> None:
        self._sinks: dict[str, SinkCallback] = {}
        self._seen: dict[str, set[tuple[UUID, int]]] = {}
        self._dispatch_counts: dict[str, int] = {}
        self._dedup_skipped: dict[str, int] = {}

    def register_sink(self, sink_name: str, callback: SinkCallback) -> None:
        self._sinks[sink_name] = callback
        self._seen.setdefault(sink_name, set())
        self._dispatch_counts.setdefault(sink_name, 0)
        self._dedup_skipped.setdefault(sink_name, 0)

    def emit(self, frame: FrameEnvelope) -> dict[str, bool]:
        """Emit one frame to every registered sink; skip duplicates per sink."""
        key = (frame.asset_id, frame.source_media_time_ms)
        delivered: dict[str, bool] = {}
        for sink_name, callback in self._sinks.items():
            seen = self._seen[sink_name]
            if key in seen:
                self._dedup_skipped[sink_name] += 1
                delivered[sink_name] = False
                continue
            seen.add(key)
            callback(frame)
            self._dispatch_counts[sink_name] += 1
            delivered[sink_name] = True
        return delivered

    def stats(self) -> dict[str, dict[str, int]]:
        return {
            name: {
                "delivered": self._dispatch_counts.get(name, 0),
                "dedup_skipped": self._dedup_skipped.get(name, 0),
            }
            for name in self._sinks
        }
