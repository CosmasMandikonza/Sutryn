from __future__ import annotations

"""
Canonical evidence provenance kinds (PR #30 reviews at 454b850 / ac083bc /
0f913bf — P0).

Every observation stored, indexed, counted, or exported must carry ONE of
these kinds. The classification is decided at the PROVIDER EXECUTION
BOUNDARY — never inferred downstream and never derived from the CURRENT
credential state:

  live_model      — stamped ONLY by a real SDK provider instance (never an
                    injected client factory) that executed with configured
                    credentials. See live_or_fixture().
  deterministic   — produced by local deterministic analysis (FFmpeg pixel
                    scene transitions, audio-track checks). Not AI output.
  human           — entered by a reviewer/educator (corrections, captures,
                    manual checkpoints).
  qa_fixture      — produced by an injected test double, or by any provider
                    run we cannot prove was live. NEVER counted as AI
                    citations, never checkpoint-eligible, always badged.
  unverified      — legacy rows created before provenance was recorded.
                    Neither provably live nor provably fixture; never
                    promoted by a later key configuration.

The API-key alone must never establish that an observation originated from
a live model: with credentials configured, an injected SDK client still
produces qa_fixture, and legacy records stay unverified.
"""

from app.config import get_settings

EVIDENCE_LIVE_MODEL = "live_model"
EVIDENCE_DETERMINISTIC = "deterministic"
EVIDENCE_HUMAN = "human"
EVIDENCE_QA_FIXTURE = "qa_fixture"
# Legacy rows created before provenance was recorded — neither provably live
# nor provably a fixture. Never promoted on the basis of a CURRENT key.
EVIDENCE_UNVERIFIED = "unverified"

ALL_EVIDENCE_KINDS = (
    EVIDENCE_LIVE_MODEL,
    EVIDENCE_DETERMINISTIC,
    EVIDENCE_HUMAN,
    EVIDENCE_QA_FIXTURE,
    EVIDENCE_UNVERIFIED,
)

DETERMINISTIC_PROVIDERS = frozenset({"ffmpeg", "deterministic", "local_pixel_analysis", ""})


def live_or_fixture(injected_client: bool, key_configured: bool) -> str:
    """
    The ONLY path to EVIDENCE_LIVE_MODEL: the provider stamps this at the
    actual execution boundary — a REAL SDK client (never an injected factory)
    running with configured credentials. Everything else is a fixture.
    An API key alone is never proof of live inference.
    """
    if injected_client or not key_configured:
        return EVIDENCE_QA_FIXTURE
    return EVIDENCE_LIVE_MODEL


def classify_provider(provider: str | None) -> str:
    """
    Name-based FALLBACK classification, used only when no provider-stamped
    evidence_kind exists. It can NEVER return live_model — key presence is
    not proof of live inference (PR #30 review at ac083bc, P0-1).
    """
    name = (provider or "").strip()
    if name.startswith("local_qa"):
        return EVIDENCE_QA_FIXTURE
    if name in DETERMINISTIC_PROVIDERS or name.startswith("ffmpeg"):
        return EVIDENCE_DETERMINISTIC
    # Named adapters (e.g. "gemini") from legacy runs cannot be verified
    # after the fact — stay unverified regardless of the CURRENT key state.
    return EVIDENCE_UNVERIFIED


def backfill_kind(provider: str | None) -> str:
    """Conservative classification for legacy rows missing evidence_kind,
    independent of the current credential state."""
    return classify_provider(provider)


def kind_is_model(kind: str | None) -> bool:
    return kind == EVIDENCE_LIVE_MODEL


def kind_is_fixture(kind: str | None) -> bool:
    return kind == EVIDENCE_QA_FIXTURE
