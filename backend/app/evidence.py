from __future__ import annotations

"""
Canonical evidence provenance kinds (PR #30 review at 454b850 — P0).

Every observation stored, indexed, counted, or exported must carry ONE of
these kinds. The classification is decided AT PRODUCTION TIME from the
provider that actually produced the row — never inferred downstream and
never assumed to be model output.

  live_model      — produced by a configured, live provider call (Gemini).
  deterministic   — produced by local deterministic analysis (FFmpeg pixel
                    scene transitions, audio-track checks). Not AI output.
  human           — entered by a reviewer/educator (corrections, captures,
                    manual checkpoints).
  qa_fixture      — produced by a local test double (mocked SDK client) or by
                    any provider run we cannot prove was live. QA fixtures are
                    NEVER counted as AI citations, never generate checkpoints,
                    and are always visibly badged in the UI.

Classification rule (deliberately conservative):
  - provider name starting with "local_qa"  -> qa_fixture
  - provider in DETERMINISTIC_PROVIDERS     -> deterministic
  - otherwise -> live_model ONLY IF a Gemini API key is configured at
    classification time; otherwise qa_fixture. An observation we cannot prove
    came from a live configured provider is treated as a fixture.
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
