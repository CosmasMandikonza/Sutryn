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
    status: Literal["completed", "not_configured", "unavailable", "failed", "skipped"]
    message: str
    model_name: str | None = None
    observations: list[InferenceObservation] = field(default_factory=list)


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

    @property
    def name(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return bool(get_settings().gemini_api_key.strip())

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
                provider=self.name,
                model_name=model_name,
                status="skipped",
                message="No extracted frames available for multimodal inference.",
            )

        client = self._client_factory(api_key) if self._client_factory is not None else genai.Client(api_key=api_key)
        selected_frames = frames[: self._max_frames_per_job]
        observations: list[InferenceObservation] = []
        errors: list[str] = []

        # 1. Source-grounded visual frame observations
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

            description = raw_text
            visible_instruments: list[str] = []
            visible_actions: list[str] = []
            anatomical_context = "not_visible"
            supported_event_label = "uncertain"
            uncertainty = "Model-generated observation from a single still frame; verify against original footage."

            try:
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict):
                    description = str(parsed.get("description") or raw_text).strip()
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
            except json.JSONDecodeError:
                pass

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
                    parsed_audio = json.loads(raw_audio) if raw_audio else {}
                    segments = parsed_audio.get("segments", []) if isinstance(parsed_audio, dict) else []
                    for seg in segments:
                        if not isinstance(seg, dict):
                            continue
                        seg_text = str(seg.get("text") or "").strip()
                        if not seg_text:
                            continue
                        start_ms = max(0, int(seg.get("start_ms") or 0))
                        end_ms = max(start_ms, int(seg.get("end_ms") or start_ms + 2000))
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

        if not observations and errors:
            return InferenceResult(
                provider=self.name,
                model_name=model_name,
                status="failed",
                message=f"Gemini inference failed across {len(errors)} request(s): {errors[0]}",
                observations=[],
            )

        suffix = f" ({len(errors)} request(s) failed)" if errors else ""
        return InferenceResult(
            provider=self.name,
            model_name=model_name,
            status="completed",
            message=(
                f"Gemini ({model_name}) generated {len(observations)} source-timed "
                f"observation(s) from {len(selected_frames)} sampled frame(s){suffix}."
            ),
            observations=observations,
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
