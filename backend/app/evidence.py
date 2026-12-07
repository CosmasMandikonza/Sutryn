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

ALL_EVIDENCE_KINDS = (EVIDENCE_LIVE_MODEL, EVIDENCE_DETERMINISTIC, EVIDENCE_HUMAN, EVIDENCE_QA_FIXTURE)

DETERMINISTIC_PROVIDERS = frozenset({"ffmpeg", "deterministic", "local_pixel_analysis", ""})


def _gemini_configured() -> bool:
    try:
        return bool(get_settings().gemini_api_key.strip())
    except Exception:
        return False


def classify_provider(provider: str | None) -> str:
    """Classify an observation's evidence kind from the producing provider."""
    name = (provider or "").strip()
    if name.startswith("local_qa"):
        return EVIDENCE_QA_FIXTURE
    if name in DETERMINISTIC_PROVIDERS or name.startswith("ffmpeg"):
        return EVIDENCE_DETERMINISTIC
    # Known named adapters count as live only when credentials are configured;
    # an unconfigured run is by definition an injected test double.
    if _gemini_configured():
        return EVIDENCE_LIVE_MODEL
    return EVIDENCE_QA_FIXTURE


def kind_is_model(kind: str | None) -> bool:
    return kind == EVIDENCE_LIVE_MODEL


def kind_is_fixture(kind: str | None) -> bool:
    return kind == EVIDENCE_QA_FIXTURE
