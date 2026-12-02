from __future__ import annotations

"""
Provider-neutral multimodal inference interface and single-producer fanout dispatcher
(Issue #6 / SUT-05).

Design goals:
  1. Fix ORION's duplicate frame-submission bug: a single producer emits each
     sampled FrameEnvelope once; FrameFanoutDispatcher guarantees any given sink
     receives at most one delivery per (asset_id, source_media_time_ms) tick.
  2. Separate deterministic FFmpeg media preprocessing from AI provider inference:
     when GEMINI_API_KEY is absent, GeminiMultimodalProvider reports
     `not_configured` without fabricating clinical observations or phases.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Literal
from uuid import UUID

from app.config import get_settings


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
    """Observation produced by a real multimodal AI provider."""

    source_media_time_ms: int
    end_media_time_ms: int
    summary: str
    modality: Literal["ai_observation", "transcript_segment"] = "ai_observation"
    model_name: str = ""
    confidence_note: str = "model_relevance_is_not_clinical_truth"


@dataclass
class InferenceResult:
    """Outcome of running a multimodal AI provider against extracted frames/audio."""

    provider: str
    status: Literal["completed", "not_configured", "unavailable", "failed", "skipped"]
    message: str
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


class GeminiMultimodalProvider(MultimodalInferenceProvider):
    """
    Gemini multimodal adapter.

    Reports `not_configured` whenever GEMINI_API_KEY is absent.
    Never fabricates surgical phases, anatomy labels, or diagnostic findings.
    """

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
        if not settings.gemini_api_key.strip():
            return InferenceResult(
                provider=self.name,
                status="not_configured",
                message=(
                    "GEMINI_API_KEY is not configured. Deterministic FFmpeg frame and audio "
                    "preprocessing completed, but AI multimodal inference did not run."
                ),
            )

        # Credentials present, but live SDK execution requires explicit integration setup
        # and verified runtime testing. Never return fabricated clinical text.
        try:
            import google.genai  # type: ignore[import-not-found]  # noqa: F401
        except ImportError:
            return InferenceResult(
                provider=self.name,
                status="unavailable",
                message=(
                    "GEMINI_API_KEY is set, but the `google-genai` SDK is not installed in "
                    "this backend environment. Install `google-genai` to enable live Gemini inference."
                ),
            )

        return InferenceResult(
            provider=self.name,
            status="unavailable",
            message=(
                f"Live Gemini inference ({settings.gemini_model}) requires an integration-tested "
                "prompt/schema invocation; no observations were fabricated."
            ),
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
