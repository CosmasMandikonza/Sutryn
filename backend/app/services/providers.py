from __future__ import annotations

"""
Provider-neutral multimodal inference interface and single-producer fanout dispatcher
(Issues #6 & #7).

Design goals:
  1. Fix ORION's duplicate frame-submission bug: a single producer emits each
     sampled FrameEnvelope once; FrameFanoutDispatcher guarantees any given sink
     receives at most one delivery per (asset_id, source_media_time_ms) tick.
  2. Integrate Gemini via the current official `google-genai` SDK
     (`from google import genai; from google.genai import types`) using extracted
     source JPEG frames and exact `source_media_time_ms` timestamps.
  3. Preserve strict clinical truthfulness:
       - If GEMINI_API_KEY is absent -> returns `not_configured` (zero observations).
       - If `google-genai` is not installed -> returns `unavailable` with install hint.
       - If an API call fails/times out -> retries with bounded backoff, then returns
         `failed` / `unavailable` with error detail and zero fabricated findings.
       - Every real model observation records provider, model, source timestamp,
         `model_generated=True`, and an explicit uncertainty note.
"""

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Literal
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
    "You are analyzing a single still frame extracted from a surgical training or simulation video. "
    "Describe ONLY what is directly visible in this image. "
    "Do NOT invent diagnoses, unseen anatomical structures, clinical safety clearance, or procedural phases "
    "that are not explicitly visible in the frame. "
    "Return strict JSON with keys: "
    '{"description": string (1-2 factual sentences of what is visible), '
    '"uncertainty_note": string (explicit statement of what cannot be confirmed from a single still frame)}.'
)


class GeminiMultimodalProvider(MultimodalInferenceProvider):
    """
    Official `google-genai` SDK multimodal adapter.

    Reports `not_configured` whenever GEMINI_API_KEY is absent.
    Never fabricates surgical phases, anatomy visibility, transcripts, or diagnoses.
    """

    def __init__(self, max_frames_per_job: int = 12, max_retries: int = 2) -> None:
        self._max_frames_per_job = max_frames_per_job
        self._max_retries = max_retries

    @property
    def name(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return bool(get_settings().gemini_api_key.strip())

    def analyze(
        self,
        frames: list[FrameEnvelope],
        audio_relative_path: str | None = None,
    ) -> InferenceResult:
        settings = get_settings()
        api_key = settings.gemini_api_key.strip()
        model_name = settings.gemini_model

        if not api_key:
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

        client = genai.Client(api_key=api_key)
        selected_frames = frames[: self._max_frames_per_job]
        observations: list[InferenceObservation] = []
        errors: list[str] = []

        for frame in selected_frames:
            img_path = get_absolute_path(frame.artifact_relative_path)
            if not img_path.is_file():
                continue
            img_bytes = img_path.read_bytes()

            raw_text: str | None = None
            last_err: Exception | None = None
            for attempt in range(self._max_retries + 1):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            _GROUNDED_FRAME_PROMPT,
                        ],
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=0.1,
                        ),
                    )
                    raw_text = (getattr(response, "text", None) or "").strip()
                    last_err = None
                    break
                except Exception as exc:
                    last_err = exc
                    if attempt < self._max_retries:
                        time.sleep(0.5 * (2**attempt))

            if last_err is not None or not raw_text:
                errors.append(f"{frame.source_media_time_ms}ms: {last_err or 'empty response'}")
                continue

            description = raw_text
            uncertainty = "Model-generated observation from a single still frame; verify against original footage."
            try:
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict):
                    description = str(parsed.get("description") or raw_text).strip()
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
                    uncertainty_note=uncertainty,
                )
            )

        if not observations and errors:
            return InferenceResult(
                provider=self.name,
                model_name=model_name,
                status="failed",
                message=f"Gemini inference failed across {len(errors)} frame(s): {errors[0]}",
                observations=[],
            )

        suffix = f" ({len(errors)} frame(s) failed)" if errors else ""
        return InferenceResult(
            provider=self.name,
            model_name=model_name,
            status="completed",
            message=(
                f"Gemini ({model_name}) generated {len(observations)} source-timed visual "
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
